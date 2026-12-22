#!/usr/bin/env python3
"""Erzeugt data/plants_index.json – kompakter Suchindex für den schnellen
ersten Seitenaufruf (Suche ist nutzbar, bevor die volle Datenbank geladen ist).

Aufruf: python3 build_plants_index.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "data" / "flora_austriaca_full.json"
DST = ROOT / "data" / "plants_index.json"

FIELDS = ("code", "scientificName", "germanName", "family", "genus", "synonyms", "edvCode")


def main() -> int:
    with SRC.open("r", encoding="utf-8") as fh:
        plants = json.load(fh)
    index = []
    for p in plants:
        if not isinstance(p, dict):
            continue
        item = {k: p.get(k) for k in FIELDS if p.get(k) not in (None, "")}
        if item.get("code") or item.get("scientificName"):
            index.append(item)
    with DST.open("w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    print(f"{len(index)} Pflanzen -> {DST} ({DST.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
