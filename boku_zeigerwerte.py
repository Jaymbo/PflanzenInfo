#!/usr/bin/env python3
"""
Konvertiert die BOKU Zeigerwerte-Excel (Karrer 2024) in ein JSON-Dictionary,
das nach wissenschaftlichem Namen durchsuchbar ist.

Quelle: https://statedv.boku.ac.at/zeigerwerte/ZW-Austria_in_Stapfia-2024.xlsx
Sheet: "ZW-Liste für Stapfia"
Spalten: Taxon, L, T, K, F, FZ, R, N, S
"""

import json
import os
import openpyxl

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
XLSX_PATH = os.path.join(DATA_DIR, "ZW-Austria_in_Stapfia-2024.xlsx")
OUTPUT_PATH = os.path.join(DATA_DIR, "boku_zeigerwerte.json")


def normalize_value(val):
    """Normalisiert einen Zeigerwert: None/'-' → '—', sonst als String."""
    if val is None:
        return "\u2014"
    s = str(val).strip()
    if s in ("-", "", "None"):
        return "\u2014"
    return s


def main():
    print(f"Lade {XLSX_PATH} ...")
    wb = openpyxl.load_workbook(XLSX_PATH, read_only=True)
    ws = wb["ZW-Liste für Stapfia"]

    # Header: Taxon, L, T, K, F, FZ, R, N, S
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    print(f"Header: {header}")

    zeigerwerte = {}
    count = 0

    for row in rows[1:]:
        taxon = row[0]
        if not taxon:
            continue
        taxon = str(taxon).strip()
        if not taxon:
            continue

        entry = {
            "taxon": taxon,
            "ellenberg_L": normalize_value(row[1]),
            "ellenberg_T": normalize_value(row[2]),
            "ellenberg_K": normalize_value(row[3]),
            "ellenberg_F": normalize_value(row[4]),
            "ellenberg_FZ": normalize_value(row[5]),
            "ellenberg_R": normalize_value(row[6]),
            "ellenberg_N": normalize_value(row[7]),
            "ellenberg_S": normalize_value(row[8]),
        }
        # Key: lowercase taxon name for matching
        zeigerwerte[taxon.lower()] = entry
        count += 1

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(zeigerwerte, f, ensure_ascii=False, indent=2)

    print(f"Fertig: {count} Arten → {OUTPUT_PATH}")

    # Print a few samples
    samples = list(zeigerwerte.items())[:5]
    for key, val in samples:
        print(f"  {val['taxon']}: L={val['ellenberg_L']} T={val['ellenberg_T']} "
              f"K={val['ellenberg_K']} F={val['ellenberg_F']} R={val['ellenberg_R']} "
              f"N={val['ellenberg_N']} S={val['ellenberg_S']}")


if __name__ == "__main__":
    main()
