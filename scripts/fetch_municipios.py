#!/usr/bin/env python3
"""Fetch the official IBGE municipality list and write data/municipios.json.

Source: https://servicodados.ibge.gov.br/api/v1/localidades/municipios (public, no key).
Run once (or to refresh); the app never calls IBGE at runtime — it serves the bundled file
via GET /api/municipios?uf=XX. Output: {"meta": {...}, "ufs": {"AC": [...names sorted...], ...}}.
Fernando de Noronha (PE) has no microrregiao, so its UF is read from regiao-imediata instead.
"""
import json
import urllib.request
from datetime import date
from pathlib import Path

API_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"


def uf_of(record: dict) -> str | None:
    micro = record.get("microrregiao")
    if micro:
        return micro["mesorregiao"]["UF"]["sigla"]
    inter = (record.get("regiao-imediata") or {}).get("regiao-intermediaria") or {}
    return (inter.get("UF") or {}).get("sigla")


def build_ufs(records: list[dict]) -> dict[str, list[str]]:
    ufs: dict[str, list[str]] = {}
    for rec in records:
        uf = uf_of(rec)
        if not uf:
            raise ValueError(f"município sem UF: {rec.get('nome')}")
        ufs.setdefault(uf, []).append(rec["nome"])
    return {uf: sorted(set(names)) for uf, names in sorted(ufs.items())}


def main() -> None:
    req = urllib.request.Request(API_URL, headers={"user-agent": "carro-certo/1.0 (data fetch)"})
    with urllib.request.urlopen(req, timeout=120) as r:
        records = json.load(r)
    ufs = build_ufs(records)
    total = sum(len(v) for v in ufs.values())
    out = {"meta": {"fonte": API_URL, "gerado_em": date.today().isoformat(), "total": total},
           "ufs": ufs}
    dest = Path(__file__).resolve().parent.parent / "data" / "municipios.json"
    dest.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"{total} municípios em {len(ufs)} UFs -> {dest}")


if __name__ == "__main__":
    main()
