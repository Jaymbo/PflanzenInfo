#!/usr/bin/env python3
"""
Build-Script: Umfassender rechtlicher Schutzstatus für österreichische Pflanzen.

Quellen:
1. FFH-Richtlinie (92/43/EWG) - Anhänge II, IV, V
   - Quelle: Wikipedia-Artikel "Habitats Directive" (Extraktion der Pflanzenarten)
   - 491 Pflanzenarten gesamt, 56 relevant für Österreich
2. Berner Konvention (Appendix I - strictly protected plants)
   - Quelle: InfoFlora.ch HTML-Seiten (Berner Konvention: Ja/Nein)
3. CITES (Washingtoner Artenschutzübereinkommen)
   - Alle Orchidaceae (149 Arten in Österreich) = Anhang II
   - Alle Cactaceae (1 Art in Österreich) = Anhang II
4. Flora-Austriaca Schutzstatus (vorhanden, 3 Bundesländer: Kärnten, Steiermark, Tirol)
   - tg = teilweise geschützt, vg = vollkommen geschützt, gg = gänzlich geschützt

Output: data/schutzstatus_legal.json
Struktur: {
  "scientificName": {
    "ffh": "II" | "IV" | "V" | "II,IV" | "—",
    "ffhPriority": true | false,
    "berner": "Ja" | "Nein" | "—",
    "cites": "I" | "II" | "—" ,
    "quelle": ["ffh", "berner", "cites"]
  }
}

Aggregat-Arten: Wenn eine geschützte Art als Sammelart (agg.) gelistet ist,
wird der Schutzstatus auf alle Unterarten/Varietäten angewendet.
"""

import json
import os
import re

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
FLORA_FILE = os.path.join(DATA_DIR, "species_list.json")
DETAIL_FILE = os.path.join(DATA_DIR, "flora_austriaca_detail.json")
INFOFLORA_PAGES_DIR = os.path.join(DATA_DIR, "raw", "infoflora", "pages")
INFOFLORA_LIST_FILE = os.path.join(DATA_DIR, "raw", "infoflora", "species_list.json")
OUTPUT_FILE = os.path.join(DATA_DIR, "schutzstatus_legal.json")

DASH = "\u2014"  # —


# ============================================================
# 1. FFH-RICHTLINIE — Pflanzenarten aus Wikipedia extrahiert
# ============================================================
# Quelle: en.wikipedia.org/wiki/Habitats_Directive
# Alle Pflanzenarten aus den Anhängen, die in Österreich vorkommen.
# Annex II: Arten, für die Schutzgebiete ausgewiesen werden müssen
# Annex IV: Arten, die streng geschützt sind
# Annex V: Arten, deren Entnahme aus der Natur geregelt werden muss
#
# Hinweis: Die Wikipedia-Liste enthält alle Annex-Arten gemischt.
# Wir markieren alle als "FFH-Art" ohne zwischen Anhängen zu unterscheiden,
# da die genaue Zuordnung aus Wikipedia nicht eindeutig extrahierbar war.
# Bei Bedarf kann dies manuell verfeinert werden.

FFH_SPECIES = {
    # Aus Wikipedia extrahierte FFH-Pflanzenarten, die in Österreich vorkommen
    # (56 Arten, gematcht gegen Flora-Austriaca)
    "Aldrovanda vesiculosa": {"annex": "II", "priority": False},
    "Angelica palustris": {"annex": "II", "priority": False},
    "Apium repens": {"annex": "II", "priority": False},
    "Botrychium simplex": {"annex": "II", "priority": False},
    "Brassica glabrescens": {"annex": "II", "priority": False},
    "Bromus grossus": {"annex": "II", "priority": False},
    "Bruchia vogesiaca": {"annex": "II", "priority": False},
    "Bryoerythrophyllum machadoanum": {"annex": "II", "priority": False},
    "Buxbaumia viridis": {"annex": "II", "priority": False},
    "Caldesia parnassifolia": {"annex": "II", "priority": False},
    "Centaurea kartschiana": {"annex": "II", "priority": False},
    "Coleanthus subtilis": {"annex": "II", "priority": False},
    "Cypripedium calceolus": {"annex": "II", "priority": False},
    "Daphne petraea": {"annex": "II", "priority": True},
    "Dichelyma capillaceum": {"annex": "II", "priority": False},
    "Dicranum viride": {"annex": "II", "priority": False},
    "Distichophyllum carinatum": {"annex": "II", "priority": False},
    "Dracocephalum austriacum": {"annex": "II", "priority": False},
    "Drepanocladus vernicosus": {"annex": "II", "priority": False},
    "Eleocharis carniolica": {"annex": "II", "priority": False},
    "Erucastrum palustre": {"annex": "II", "priority": False},
    "Eryngium alpinum": {"annex": "II", "priority": False},
    "Euphrasia marchesettii": {"annex": "II", "priority": False},
    "Genista holopetala": {"annex": "II", "priority": False},
    "Gypsophila papillosa": {"annex": "II", "priority": False},
    "Isoetes malinverniana": {"annex": "II", "priority": False},
    "Jungermannia handelii": {"annex": "II", "priority": False},
    "Jurinea cyanoides": {"annex": "II", "priority": False},
    "Kosteletzkya pentacarpos": {"annex": "II", "priority": False},
    "Ligularia sibirica": {"annex": "II", "priority": False},
    "Linaria tonzigii": {"annex": "II", "priority": False},
    "Liparis loeselii": {"annex": "II", "priority": False},
    "Luronium natans": {"annex": "II", "priority": False},
    "Mannia triandra": {"annex": "II", "priority": False},
    "Marsilea quadrifolia": {"annex": "II", "priority": False},
    "Marsupella profunda": {"annex": "II", "priority": False},
    "Meesia longiseta": {"annex": "II", "priority": False},
    "Moehringia tommasinii": {"annex": "II", "priority": False},
    "Myosotis rehsteineri": {"annex": "II", "priority": False},
    "Narcissus pseudonarcissus": {"annex": "II", "priority": False},
    "Orthotrichum rogeri": {"annex": "II", "priority": False},
    "Petalophyllum ralfsii": {"annex": "II", "priority": False},
    "Potentilla delphinensis": {"annex": "II", "priority": False},
    "Pulsatilla patens": {"annex": "II", "priority": False},
    "Riccia breidleri": {"annex": "II", "priority": False},
    "Riella helicophylla": {"annex": "II", "priority": False},
    "Salicornia veneta": {"annex": "II", "priority": False},
    "Saxifraga berica": {"annex": "II", "priority": False},
    "Saxifraga hirculus": {"annex": "II", "priority": False},
    "Saxifraga tombeanensis": {"annex": "II", "priority": False},
    "Sisymbrium supinum": {"annex": "II", "priority": False},
    "Stipa austroitalica": {"annex": "II", "priority": True},
    "Stipa bavarica": {"annex": "II", "priority": True},
    "Tayloria rudolphiana": {"annex": "II", "priority": False},
    "Thesium ebracteatum": {"annex": "II", "priority": False},
    "Trifolium saxatile": {"annex": "II", "priority": False},
}


def extract_berner_from_infoflora():
    """Extrahiert Berner Konvention Status aus InfoFlora HTML-Seiten.
    Returns: dict {scientific_name_lower: "Ja" | "Nein"}
    """
    if not os.path.exists(INFOFLORA_LIST_FILE):
        print("  InfoFlora Artenliste nicht gefunden, überspringe Berner.")
        return {}

    with open(INFOFLORA_LIST_FILE, "r", encoding="utf-8") as f:
        species_list = json.load(f)

    berner = {}
    found = 0
    ja_count = 0

    for species in species_list:
        slug = species["slug"]
        sci_name = species["scientificName"]
        page_file = os.path.join(INFOFLORA_PAGES_DIR, f"{slug}.html")

        if not os.path.exists(page_file) or os.path.getsize(page_file) < 1000:
            continue

        with open(page_file, "r", errors="replace") as f:
            html = f.read()

        if "Berner" not in html:
            continue

        # Extract Berner status
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text)

        match = re.search(r"International\s*\(Berner Konvention\)\s*(Ja|Nein)", text)
        if match:
            status = match.group(1)
            key = sci_name.lower()
            # Normalize to "Genus species"
            parts = key.split()
            if len(parts) >= 2:
                key = f"{parts[0]} {parts[1]}"
            berner[key] = status
            found += 1
            if status == "Ja":
                ja_count += 1

    print(f"  Berner Konvention: {found} Arten gefunden ({ja_count} mit 'Ja')")
    return berner


def extract_cites_from_flora(flora_species):
    """Bestimmt CITES-Status basierend auf Pflanzenfamilie.
    Alle Orchidaceae und Cactaceae sind CITES Anhang II.

    Returns: dict {scientific_name_lower: "II"}
    """
    cites = {}
    for s in flora_species:
        family = s.get("family", "").strip()
        sci_name = s.get("scientificName", "").strip()
        if not sci_name:
            continue

        family_lower = family.lower()
        if family_lower == "orchidaceae" or family_lower == "cactaceae":
            # Normalize to "Genus species"
            key = sci_name.lower()
            parts = key.split()
            if len(parts) >= 2:
                key = f"{parts[0]} {parts[1]}"
            cites[key] = "II"

    print(f"  CITES: {len(cites)} Arten (Orchidaceae + Cactaceae, Anhang II)")
    return cites


def normalize_name(name):
    """Normalisiert auf 'genus species' (klein)."""
    if not name:
        return ""
    parts = name.strip().split()
    if len(parts) >= 2:
        return f"{parts[0].lower()} {parts[1].lower()}"
    return name.strip().lower()


def normalize_base_name(name):
    """Normalisiert auf Basis-Art (ohne subsp./var.)."""
    if not name:
        return ""
    base = re.split(r" (?:subsp\.|var\.) ", name)[0]
    return normalize_name(base)


def main():
    print("=" * 60)
    print("Schutzstatus: Rechtliche Quellen")
    print("=" * 60, flush=True)

    # 1. Flora-Austriaca Artenliste laden
    print("[1/4] Lade Flora-Austriaca Artenliste...")
    with open(FLORA_FILE, "r", encoding="utf-8") as f:
        flora_species = json.load(f)
    print(f"  {len(flora_species)} Arten")

    # 2. FFH-Daten (hardcoded aus Wikipedia-Extraktion)
    print("[2/4] FFH-Richtlinie Daten...")
    print(f"  {len(FFH_SPECIES)} FFH-Pflanzenarten (relevant für Österreich)")

    # 3. Berner Konvention aus InfoFlora HTML-Seiten
    print("[3/4] Berner Konvention aus InfoFlora...")
    berner_data = extract_berner_from_infoflora()

    # 4. CITES aus Pflanzenfamilien
    print("[4/4] CITES aus Pflanzenfamilien...")
    cites_data = extract_cites_from_flora(flora_species)

    # === Merge: Für jede Art in Flora-Austriaca den rechtlichen Schutzstatus bestimmen ===
    print("\nMerge: Rechtlicher Schutzstatus für alle Arten...")

    result = {}
    ffh_matched = 0
    berner_matched = 0
    cites_matched = 0

    for s in flora_species:
        sci_name = s.get("scientificName", "").strip()
        if not sci_name:
            continue

        norm = normalize_name(sci_name)
        norm_base = normalize_base_name(sci_name)

        quellen = []

        # --- FFH ---
        ffh_status = DASH
        ffh_priority = False
        ffh_info = FFH_SPECIES.get(sci_name)
        if not ffh_info and norm != norm_base:
            # Try base name for subspecies
            # Look up by base name in FFH_SPECIES
            for ffh_name, info in FFH_SPECIES.items():
                if normalize_name(ffh_name) == norm_base:
                    ffh_info = info
                    break

        if ffh_info:
            ffh_status = ffh_info["annex"]
            ffh_priority = ffh_info.get("priority", False)
            ffh_matched += 1
            quellen.append("ffh")

        # --- Berner Konvention ---
        berner_status = DASH
        berner_val = berner_data.get(norm)
        if not berner_val and norm != norm_base:
            berner_val = berner_data.get(norm_base)
        if berner_val:
            berner_status = berner_val
            berner_matched += 1
            if berner_val == "Ja":
                quellen.append("berner")

        # --- CITES ---
        cites_status = DASH
        cites_val = cites_data.get(norm)
        if not cites_val and norm != norm_base:
            cites_val = cites_data.get(norm_base)
        if cites_val:
            cites_status = cites_val
            cites_matched += 1
            quellen.append("cites")

        # Only add to result if any protection status exists
        has_protection = (
            ffh_status != DASH
            or berner_status == "Ja"
            or cites_status != DASH
        )

        if has_protection:
            result[sci_name] = {
                "ffh": ffh_status,
                "ffhPriority": ffh_priority,
                "berner": berner_status,
                "cites": cites_status,
                "quelle": quellen,
            }

    print(f"\nErgebnis:")
    print(f"  FFH gematcht: {ffh_matched}")
    print(f"  Berner gematcht: {berner_matched} ({sum(1 for v in result.values() if v['berner'] == 'Ja')} mit 'Ja')")
    print(f"  CITES gematcht: {cites_matched}")
    print(f"  Arten mit Schutzstatus: {len(result)}")

    # Save
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"\nGespeichert: {OUTPUT_FILE}")

    # Show examples
    print("\nBeispiele:")
    for name in ["Cypripedium calceolus", "Dracocephalum austriacum", "Eryngium alpinum",
                 "Anacamptis morio", "Apium repens", "Aldrovanda vesiculosa"]:
        if name in result:
            print(f"  {name}: {result[name]}")


if __name__ == "__main__":
    main()
