#!/usr/bin/env python3
"""
Build-Script: Rote Liste Österreich (Schratt-Ehrendorfer 2022) aus Burgenland-PDF.

Quelle:
- Burgenland Rote Liste PDF (burgenland.at), die als Referenzspalte "RLÖ3"
  die österreichischen Rote-Liste-Werte nach Schratt-Ehrendorfer et al. (2022)
  enthält. Die PDF deckt nur Arten ab, die in Burgenland vorkommen (~1.085
 匹配 unserer 10.230 Arten).
- Originalpublikation: Schratt-Ehrendorfer, L. et al. (2022): Rote Liste der
  Farn- und Blütenpflanzen Österreichs. Stapfia 114.

IUCN-Kategorien: RE, CR, EN, VU, NT, LC, DD, NE (ne = Neophyt, nicht bewertet)

Voraussetzung: /tmp/burgenland_rl.txt (Text-Extraktion der PDF via pdftotext)

Output: data/rote_liste_2022.json
Struktur: { "genus species": "VU" | "LC" | ... }
"""

import json
import os
import re

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
FLORA_FILE = os.path.join(DATA_DIR, "species_list.json")
DETAIL_FILE = os.path.join(DATA_DIR, "flora_austriaca_detail.json")
BURGENLAND_TXT = "/tmp/burgenland_rl.txt"
OUTPUT_FILE = os.path.join(DATA_DIR, "rote_liste_2022.json")


def is_latin_name(line):
    """Prüft, ob eine Zeile wie ein wissenschaftlicher Artname aussieht."""
    if not line or len(line) < 5:
        return False
    if not (line[0].isupper() and len(line) > 1 and line[1].islower()):
        return False
    if " " not in line:
        return False
    if "Bgld" in line or "Anm" in line:
        return False
    first_word = line.split()[0]
    if not first_word.replace("-", "").isalpha():
        return False
    # Zweites Wort muss kleinbuchstabig beginnen (Epitheton)
    parts = line.split()
    if len(parts) >= 2 and parts[1][0].isupper():
        return False
    return True


def is_iucn_code(line):
    """Prüft, ob eine Zeile ein IUCN-Code ist."""
    iucn_set = {
        "RE", "CR", "EN", "VU", "NT", "LC", "DD", "NE", "ne",
        "RE?", "CR?", "EN?", "VU?", "NT?", "LC?", "DD?",
    }
    return line in iucn_set


def normalize_name(name):
    """Normalisiert einen wissenschaftlichen Namen für das Matching.
    Gibt 'genus species' kleingeschrieben zurück (wie merge_data.py)."""
    if not name:
        return ""
    name = re.sub(r"\s+s\.(str|lat)\.?", "", name).strip()
    name = re.sub(r"\s*\(subsp\..*?\)", "", name).strip()
    name = re.sub(r"\s+subsp\.?.*", "", name).strip()
    name = re.sub(r"\s+var\.?.*", "", name).strip()
    name = re.sub(r"\s+agg\.?", "", name).strip()
    name = re.sub(r"\s*\(.*\)", "", name).strip()
    # Kleinschreibung für Konsistenz mit merge_data.py
    parts = name.split()
    if len(parts) >= 2:
        return f"{parts[0].lower()} {parts[1].lower()}"
    return name.lower()


def parse_burgenland_pdf():
    """Parst die Text-Extraktion der Burgenland-PDF und extrahiert
    alle Artnamen mit ihren österreichischen Rote-Liste-Werten (IUCN).

    Returns:
        dict: { "Genus species": "VU" | "LC" | ... }
    """
    if not os.path.exists(BURGENLAND_TXT):
        print(f"  ERROR: {BURGENLAND_TXT} nicht gefunden!")
        print("  Bitte zuerst: pdftotext -layout burgenland_rl.pdf > /tmp/burgenland_rl.txt")
        return {}

    with open(BURGENLAND_TXT, "r", errors="replace") as f:
        lines = [l.strip() for l in f.readlines()]

    # Tabellenbeginn finden
    start_idx = None
    for i, line in enumerate(lines):
        if line == "Abies alba":
            start_idx = i
            break
    if start_idx is None:
        print("  ERROR: Tabellenbeginn (Abies alba) nicht gefunden!")
        return {}

    # Tabellenende (Literatur-Verzeichnis)
    table_end = len(lines)
    for j in range(start_idx, len(lines)):
        if "Literatur" in lines[j] or "LITERATUR" in lines[j]:
            table_end = j
            break

    print(f"  Tabelle: Zeile {start_idx} bis {table_end}")

    # Block für Block parsen
    results = {}
    i = start_idx
    while i < table_end:
        line = lines[i]

        if not line:
            i += 1
            continue

        if is_latin_name(line):
            # Sammle aufeinanderfolgende lateinische Namen
            latin_names = []
            while i < table_end and is_latin_name(lines[i]):
                latin_names.append(lines[i])
                i += 1
                while i < table_end and not lines[i]:
                    i += 1

            # "Synonym"-Zeile überspringen
            while i < table_end and lines[i] == "Synonym":
                i += 1
                while i < table_end and not lines[i]:
                    i += 1

            # Deutsche Namen und andere Nicht-IUCN-Zeilen überspringen
            while i < table_end and lines[i] and not is_iucn_code(lines[i]) and not is_latin_name(lines[i]):
                val = lines[i]
                # Stop bei Indikator-Zeichen
                if val in {"e", "u", "n", "s", "†", "✓"} or val.startswith("●") or val.replace("-", "").replace(".", "").isdigit():
                    break
                i += 1
                while i < table_end and not lines[i]:
                    i += 1

            # IUCN-Codes sammeln
            iucn_codes = []
            while i < table_end and is_iucn_code(lines[i]):
                iucn_codes.append(lines[i])
                i += 1
                while i < table_end and not lines[i]:
                    i += 1

            # Namen mit Codes matchen
            if latin_names and iucn_codes:
                if len(latin_names) == len(iucn_codes):
                    for name, code in zip(latin_names, iucn_codes):
                        results[name] = code
                elif len(iucn_codes) == 1:
                    for name in latin_names:
                        results[name] = iucn_codes[0]
                else:
                    for j_idx in range(min(len(latin_names), len(iucn_codes))):
                        results[latin_names[j_idx]] = iucn_codes[j_idx]
        else:
            i += 1

    # Nur lateinische Namen behalten
    latin_re = re.compile(r"^[A-Z][a-z]+ [a-z\-]+")
    cleaned = {name: code for name, code in results.items() if latin_re.match(name)}

    print(f"  Geparst: {len(cleaned)} lateinische Artnamen mit IUCN-Code")
    return cleaned


def main():
    print("=" * 60)
    print("Rote Liste Österreich (Schratt-Ehrendorfer 2022)")
    print("Quelle: Burgenland-PDF (Referenzspalte RLÖ3)")
    print("=" * 60, flush=True)

    # 1. Burgenland-PDF parsen
    print("[1/3] Parse Burgenland-PDF...")
    raw_results = parse_burgenland_pdf()

    # 2. Flora-Austriaca laden für Matching
    print("[2/3] Lade Flora-Austriaca für Matching...")
    with open(DETAIL_FILE, "r", encoding="utf-8") as f:
        flora_data = json.load(f)

    # Lookup-Tabellen aufbauen
    our_species = {p["scientificName"] for p in flora_data}
    our_species_normalized = {normalize_name(p["scientificName"]): p["scientificName"] for p in flora_data}

    # Synonym-Lookup (beide Formen: Original und normalisiert)
    synonym_lookup = {}
    for p in flora_data:
        syn = p.get("synonyms", "")
        if syn and syn != "\u2014":
            for s in syn.split(","):
                s = s.strip()
                if s:
                    synonym_lookup[s] = p["scientificName"]
                    synonym_lookup[normalize_name(s)] = p["scientificName"]

    # 3. Matchen
    print("[3/3] Matche gegen Flora-Austriaca...")
    matched = {}
    for name, code in raw_results.items():
        norm = normalize_name(name)
        # Direkter Match (original name)
        if name in our_species:
            matched[norm] = code
            continue
        # Normalisierter Match
        if norm in our_species_normalized:
            matched[norm] = code
            continue
        # Synonym-Match (original)
        if name in synonym_lookup:
            matched[normalize_name(synonym_lookup[name])] = code
            continue
        # Synonym-Match (normalisiert)
        if norm in synonym_lookup:
            matched[normalize_name(synonym_lookup[norm])] = code
            continue

    # Statistik
    from collections import Counter
    code_dist = Counter(matched.values())

    print(f"\nErgebnis:")
    print(f"  Geparst aus PDF: {len(raw_results)} Arten")
    print(f"  Gematcht mit DB: {len(matched)} Arten")
    print(f"\n  IUCN-Code-Verteilung:")
    for code, count in code_dist.most_common():
        print(f"    {code:5s}: {count}")

    # Speichern
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(matched, f, ensure_ascii=False, indent=2)
    print(f"\n  Gespeichert: {OUTPUT_FILE}")

    # Beispiele
    print("\n  Beispiele:")
    for name in ["Abies alba", "Acer campestre", "Dracocephalum austriacum",
                 "Cypripedium calceolus", "Pulsatilla patens"]:
        norm = normalize_name(name)
        if norm in matched:
            print(f"    {name:40s} -> {matched[norm]}")
        else:
            print(f"    {name:40s} -> (nicht in Burgenland-PDF)")

if __name__ == "__main__":
    main()
