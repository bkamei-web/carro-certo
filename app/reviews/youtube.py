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

    python -m app.reviews.youtube                  # all catalog models
    python -m app.reviews.youtube --brand BYD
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


def channels():
    """Curated channels: {"channels": [{"id": "UC...", "name": "...", "verified": true}]}. Unverified ones are ignored."""
    try:
        data = json.loads((DATA_DIR / "youtube_channels.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return {c["id"]: c["name"] for c in data.get("channels", []) if c.get("verified") and c.get("id", "").startswith("UC")}


def _is_review(title, model):
    t = _norm(title)
    return _norm(model) in t and any(w in t for w in REVIEW_WORDS)


def fetch_model(brand, model, client: httpx.Client | None = None, key=None, today=None):
    """Searches each curated channel for '<brand> <model>' reviews (search.list costs 100 quota units per call, so the
    search is per channel only when the list is short; otherwise one regional search filtered by channel)."""
    init()
    key = key or os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise RuntimeError("YOUTUBE_API_KEY não configurada")
    allowed = channels()
    if not allowed:
        return {"saved": 0, "note": "nenhum canal verificado em data/youtube_channels.json"}
    client = client or httpx.Client(timeout=20)
    today = today or date.today()
    after = datetime(today.year - MAX_AGE_YEARS, today.month, 1, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    r = client.get(f"{API}/search", params={"key": key, "part": "snippet", "type": "video", "q": f"{brand} {model} avaliação",
                                            "regionCode": "BR", "relevanceLanguage": "pt", "maxResults": 50, "publishedAfter": after,
                                            "videoDuration": "medium"})
    r.raise_for_status()
    items = [i for i in r.json().get("items", []) if i["snippet"]["channelId"] in allowed and _is_review(i["snippet"]["title"], model)]
    if not items:
        return {"saved": 0}
    ids = [i["id"]["videoId"] for i in items]
    st = client.get(f"{API}/videos", params={"key": key, "part": "statistics", "id": ",".join(ids)})
    st.raise_for_status()
    views = {v["id"]: int(v.get("statistics", {}).get("viewCount", 0)) for v in st.json().get("items", [])}
    now = datetime.now(timezone.utc).isoformat()
    with db.session() as con:
        for i in items:
            s = i["snippet"]
            con.execute("INSERT OR REPLACE INTO youtube_videos VALUES (?,?,?,?,?,?,?,?,?)",
                        (i["id"]["videoId"], brand, model, s["title"], s["channelId"], s["channelTitle"], s["publishedAt"][:10],
                         views.get(i["id"]["videoId"]), now))
    return {"saved": len(items)}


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


def main(argv=None):
    from .. import pricing
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--brand")
    a = ap.parse_args(argv)
    db.init_db()
    print("removidos (mais de 30 dias):", purge_stale())
    for b, m in sorted({(c["brand"], c["model"]) for c in pricing.catalog() if not a.brand or c["brand"].lower() == a.brand.lower()}):
        print(b, m, fetch_model(b, m))


if __name__ == "__main__":
    main()
