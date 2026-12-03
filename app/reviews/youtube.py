"""Video reviews from YouTube, through the official YouTube Data API v3 (key in YOUTUBE_API_KEY).

What this does and does not do, because of YouTube's API policies:
- Lists review videos per catalog model as links (title, channel, date, YouTube's own view count), never as a score:
  API data may not be mixed with outside data into derived scores, so videos do not change the reputation 0-100.
- Stored API data (titles, channel names, counts) is refreshed or deleted within 30 days: rows older than
  REFRESH_DAYS are not shown and are purged on the next fetch.
- Videos are not downloaded and transcripts are not read. A person who watches a review may record the reviewer's own
  stated verdict as an expert review with source 'youtube' (CSV feed); that is editorial data, not API data.
- Only channels in data/youtube_channels.json are kept (curated list of automotive press and reviewers), so ads,
  automaker promos and reaction videos stay out. Confirm each channel id before enabling it.

    python -m app.reviews.youtube                  # all catalog models, all curated channels (run weekly)
"""
from __future__ import annotations
import argparse
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
import httpx
from .. import db
from ..config import DATA_DIR
from ..offers.store import _norm

API = "https://www.googleapis.com/youtube/v3"
REFRESH_DAYS = 30
MAX_AGE_YEARS = 4
SQL = """
CREATE TABLE IF NOT EXISTS youtube_videos (
  video_id TEXT, brand TEXT, model TEXT, title TEXT, channel_id TEXT, channel_title TEXT, published_at TEXT,
  views INTEGER, fetched_at TEXT, PRIMARY KEY (video_id, brand, model));
"""
REVIEW_WORDS = ("avaliacao", "teste", "review", "comparativo", "andamos", "dirigimos", "impressoes", "test drive", "vale a pena", "longa duracao")


def init():
    with db.session() as con:
        con.executescript(SQL)


def _channel_entries():
    try:
        return json.loads((DATA_DIR / "youtube_channels.json").read_text(encoding="utf-8")).get("channels", [])
    except FileNotFoundError:
        return []


def channels():
    """Curated channels: {"channels": [{"id": "UC...", "name": "...", "verified": true}]}. Unverified ones are ignored."""
    return {c["id"]: c["name"] for c in _channel_entries() if c.get("verified") and (c.get("id") or "").startswith("UC")}


def resolve_handles(client, key) -> tuple[dict, list]:
    """Entries with a handle but no id yet ("resolve": true): asks YouTube which channel the handle is (channels.list
    forHandle, 1 quota unit) and accepts it only if its title contains the expected name ("match"), so a wrong or
    taken handle never brings in another channel. Returns ({id: name}, [notes for the admin])."""
    found, notes = {}, []
    for c in _channel_entries():
        if not c.get("resolve") or (c.get("id") or "").startswith("UC") or not c.get("handle"):
            continue
        try:
            items = _get(client, "channels", key=key, part="snippet", forHandle=c["handle"]).get("items", [])
        except httpx.HTTPError as e:
            notes.append(f"{c['name']}: erro ao consultar {c['handle']} ({type(e).__name__})")
            continue
        title = (items[0]["snippet"].get("title") or "") if items else ""
        squash = lambda x: _norm(x).replace(" ", "")  # noqa: E731  ('Auto Super' vs 'Autosuper')
        if items and squash(c.get("match") or c["name"]) in squash(title):
            found[items[0]["id"]] = c["name"]
            notes.append(f"{c['name']}: {c['handle']} = {items[0]['id']} ({title})")
        else:
            notes.append(f"{c['name']}: {c['handle']} não confere ({title or 'não existe'}); canal ignorado")
    return found, notes


def _is_review(title, model):
    t = _norm(title)
    return _norm(model) in t and any(w in t for w in REVIEW_WORDS)


def _get(client, path, **params):
    r = client.get(f"{API}/{path}", params=params)
    r.raise_for_status()
    return r.json()


# Inside one clause of a title, models named after these words are references, not the subject:
# 'melhor que Strada e Toro', 'anda como o Tracker', 'rival da Hilux e da Ranger', 'supera o BYD Dolphin'.
REFERENCE_CUES = {"que", "como", "supera", "rival", "rivais", "contra", "concorrente", "concorrentes", "substituto", "sucessor",
                  "mirando", "enfrentar", "enfrenta", "encarar", "encara", "atacara", "primo", "parece", "igual", "brigar", "briga", "bater"}
COMPARISON_SAFE = {"que", "como", "primo", "parece", "igual", "supera"}  # still references inside a comparison title
# 'X do Y' is a reference after these nouns: 'SUV da Hilux', 'preço de T-Cross', 'porte de Haval H6', 'potência do Yaris'
REFERENCE_NOUNS = {"suv", "picape", "sedan", "seda", "hatch", "preco", "porte", "tamanho", "potencia", "sucessor", "rival"}
OF_WORDS = {"do", "da", "de", "dos", "das"}
COMPARISON = (" x ", " vs ", " versus ", "comparativo", " ou ")
CLAUSE_SPLIT = re.compile(r"[?!:|;]+|\s[-–—]\s|[.,](?=\s)")


def _words(text):
    return _norm(re.sub(r"[^\w ]", " ", text)).split()


def models_in_title(title, models, other_brands):
    """Catalog models a review title is about. Comparisons ('Kicks x HR-V', 'Tera, Polo ou Nivus?') count for each
    model; a model only cited as a reference ('melhor que o Corolla', 'preço de VW T-Cross e Hyundai Creta') does not;
    nor does one whose brand is absent while another brand is named ('Commander elétrico da Leapmotor')."""
    full = " " + " ".join(_words(title)) + " "
    comparison = any(c in full for c in COMPARISON)
    cues = (COMPARISON_SAFE if comparison else REFERENCE_CUES)
    out = []
    for clause in CLAUSE_SPLIT.split(title):
        w = _words(clause)
        cut = len(w)  # words from this index on are a reference zone
        for k, x in enumerate(w):
            if x == "que" and k > 0 and w[k - 1] in ("o", "por", "pra", "para"):
                continue  # 'o que mudou', 'por que comprar': not a comparison
            if x in cues or (x in OF_WORDS and k > 0 and w[k - 1] in REFERENCE_NOUNS):
                cut = k
                break
        for brand, model in models:
            m = _words(model)
            if not m or (brand, model) in out:
                continue
            starts = [k for k in range(len(w) - len(m) + 1) if w[k:k + len(m)] == m and k < cut]
            if not starts:
                continue
            b = _words(brand)
            has_brand = f" {' '.join(b)} " in full or (b == ["volkswagen"] and " vw " in full)
            if not (has_brand or (len("".join(m)) >= 5 and not "".join(m).isdigit())):
                continue  # short names ('208', 'C3', 'King') need the brand
            rest = full.replace(f" {' '.join(m)} ", " ")  # 'Dolphin Mini' is not the brand Mini
            if not has_brand and any(f" {ob} " in rest for ob in other_brands if ob != " ".join(b)):
                continue
            if any(o_m != model and _words(o_m)[:len(m)] == m and len(_words(o_m)) > len(m) and (o_b, o_m) in out for o_b, o_m in out):
                continue  # 'Onix Plus' already matched: not also 'Onix'
            out.append((brand, model))
    return out


def fetch_all(client: httpx.Client | None = None, key=None, today=None, max_pages=40):
    """Reads each curated channel's uploads (playlistItems.list, 1 quota unit per 50 videos, from the 10,000-unit daily
    budget; search.list is not used) back to MAX_AGE_YEARS, keeps review-like titles that name a catalog model, and
    stores them with YouTube's view count. About 5 channels x 40 pages + view lookups: a few hundred units a run."""
    from .. import pricing
    init()
    key = key or os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise RuntimeError("YOUTUBE_API_KEY não configurada")
    client = client or httpx.Client(timeout=20)
    allowed = channels()
    resolved, handle_notes = resolve_handles(client, key)
    allowed.update(resolved)
    if not allowed:
        return {"saved": 0, "note": "nenhum canal verificado em data/youtube_channels.json"}
    today = today or date.today()
    oldest = date(today.year - MAX_AGE_YEARS, today.month, 1).isoformat()
    models = sorted({(c["brand"], c["model"]) for c in pricing.catalog()}, key=lambda bm: -len(bm[1]))  # 'Onix Plus' before 'Onix'
    from .importers import KNOWN_BRANDS
    other = KNOWN_BRANDS | {_norm(c["brand"]) for c in pricing.catalog()}
    found, stats = [], {}
    ch = _get(client, "channels", key=key, part="contentDetails", id=",".join(allowed), maxResults=50)
    uploads = {c["id"]: c["contentDetails"]["relatedPlaylists"]["uploads"] for c in ch.get("items", [])}
    for cid, pl in uploads.items():
        token, pages, n = None, 0, 0
        while pages < max_pages:
            page = _get(client, "playlistItems", key=key, part="snippet", playlistId=pl, maxResults=50, **({"pageToken": token} if token else {}))
            pages += 1
            stop = False
            for it in page.get("items", []):
                sn = it["snippet"]
                pub = (sn.get("publishedAt") or "")[:10]
                if pub and pub < oldest:
                    stop = True
                    continue
                title, vid = sn.get("title", ""), sn.get("resourceId", {}).get("videoId")
                if not vid or not any(w in _norm(title) for w in REVIEW_WORDS):
                    continue
                for b, m in models_in_title(title, models, other):
                    found.append((vid, b, m, title, cid, allowed[cid], pub))
                    n += 1
            token = page.get("nextPageToken")
            if stop or not token:
                break
        stats[allowed[cid]] = {"paginas": pages, "videos": n}
    views = {}
    ids = sorted({f[0] for f in found})
    for k in range(0, len(ids), 50):
        for v in _get(client, "videos", key=key, part="statistics", id=",".join(ids[k:k + 50])).get("items", []):
            views[v["id"]] = int(v.get("statistics", {}).get("viewCount", 0))
    now = datetime.now(timezone.utc).isoformat()
    with db.session() as con:
        for vid, b, m, title, cid, cname, pub in found:
            con.execute("INSERT OR REPLACE INTO youtube_videos VALUES (?,?,?,?,?,?,?,?,?)", (vid, b, m, title, cid, cname, pub, views.get(vid), now))
    return {"saved": len(found), "por_canal": stats, **({"canais_por_arroba": handle_notes} if handle_notes else {})}


def purge_stale(now=None):
    init()
    cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=REFRESH_DAYS)).isoformat()
    with db.session() as con:
        return con.execute("DELETE FROM youtube_videos WHERE fetched_at < ?", (cutoff,)).rowcount


def videos_for(car, limit=5, now=None):
    """Fresh review videos for a catalog version's model, newest first. Links only; never part of the score."""
    init()
    cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=REFRESH_DAYS)).isoformat()
    with db.session() as con:
        rows = con.execute("SELECT * FROM youtube_videos WHERE brand=? AND model=? AND fetched_at >= ? ORDER BY published_at DESC LIMIT ?",
                           (car["brand"], car["model"], cutoff, limit)).fetchall()
    return [{"titulo": r["title"], "canal": r["channel_title"], "publicado_em": r["published_at"],
             "visualizacoes_no_youtube": r["views"], "link": f"https://www.youtube.com/watch?v={r['video_id']}"} for r in rows]


def last_fetch():
    init()
    with db.session() as con:
        return con.execute("SELECT MAX(fetched_at) FROM youtube_videos").fetchone()[0]


def start_scheduler(every_days=7):
    """Refreshes video links weekly inside the app when YOUTUBE_API_KEY is set (CARROCERTO_YOUTUBE_REFRESH=off disables).
    Weekly keeps stored API data well inside the 30-day refresh rule and costs a few hundred of the 10,000 daily units."""
    import logging
    import threading
    import time
    if not os.environ.get("YOUTUBE_API_KEY") or os.environ.get("CARROCERTO_YOUTUBE_REFRESH", "weekly") == "off":
        return None
    log = logging.getLogger("carrocerto.youtube")

    def loop():
        while True:
            try:
                last = last_fetch()
                if not last or datetime.fromisoformat(last) < datetime.now(timezone.utc) - timedelta(days=every_days):
                    purge_stale()
                    log.info("youtube refresh: %s", fetch_all())
            except Exception:
                log.exception("youtube refresh failed")
            time.sleep(6 * 3600)

    t = threading.Thread(target=loop, daemon=True, name="youtube-refresh")
    t.start()
    return t


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.parse_args(argv)
    db.init_db()
    print("removidos (mais de 30 dias):", purge_stale())
    print(json.dumps(fetch_all(), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
