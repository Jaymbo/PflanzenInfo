#!/usr/bin/env python3
"""
Merge-Script: Kombiniert alle 4 Datenquellen.

Quellen:
1. Flora-Austriaca: Schutzstatus, Soziologie, Rote Liste, Bienenfutter, Ausbreitung etc.
   + Text-Ellenberg/Landolt-Werte
2. BOKU (Karrer 2024): Numerische Ellenberg-Werte (L, T, K, F, R, N, S)
3. InfoFlora.ch: Numerische Landolt-Werte, Lebensform, Lebensraum, Rote Liste CH,
   Schutzstatus CH, Blütezeit, Verbreitung global
4. i-flora.com: Synonyme, Lebensraum, Verbreitung Europa, Status (einheimisch/neophytisch)

Matching: Über wissenschaftlichen Namen (case-insensitive).
Output: data/flora_austriaca_full.json (für die App)
"""

import json
import os
import re

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DETAIL_FILE = os.path.join(DATA_DIR, "flora_austriaca_detail.json")
BOKU_FILE = os.path.join(DATA_DIR, "boku_zeigerwerte.json")
INFOFLORA_FILE = os.path.join(DATA_DIR, "infoflora_parsed.json")
IFLORA_FILE = os.path.join(DATA_DIR, "iflora_parsed.json")
SCHUTZSTATUS_LEGAL_FILE = os.path.join(DATA_DIR, "schutzstatus_legal.json")
ROTE_LISTE_2022_FILE = os.path.join(DATA_DIR, "rote_liste_2022.json")
OUTPUT_FILE = os.path.join(DATA_DIR, "flora_austriaca_full.json")

DASH = "\u2014"  # —


def generate_code(scientific_name):
    """Generiert 6-Buchstaben-Code: 3× Gattung + 3× Art (z.B. Pruavi für Prunus avium)."""
    parts = scientific_name.split()
    if len(parts) < 2:
        return ""
    genus = parts[0][:3]
    species = parts[1][:3]
    code = (genus + species).lower()
    return code[0].upper() + code[1:]


def normalize_name(name):
    """Normalisiert wissenschaftliche Namen für Matching (klein, ohne Autor)."""
    if not name:
        return ""
    # Nur Gattung + Art (erste zwei Wörter), kleingeschrieben
    parts = name.strip().split()
    if len(parts) >= 2:
        return f"{parts[0].lower()} {parts[1].lower()}"
    return name.strip().lower()


def normalize_base_name(name):
    """Normalisiert auf Basis-Art (ohne subsp./var.) für erweitertes Matching."""
    if not name:
        return ""
    base = re.split(r" (?:subsp\.|var\.) ", name)[0]
    return normalize_name(base)


def try_fuzzy_match(norm_name, data):
    """
    Versucht Fuzzy-Matching für Namensvarianten:
    - 'theophrastii' vs 'theophrasti' (doppeltes i am Ende)
    """
    parts = norm_name.split()
    if len(parts) < 2:
        return None

    genus = parts[0]
    species = parts[1]

    # Versuch 1: Doppel-i am Ende entfernen (theophrastii → theophrasti)
    if species.endswith("ii"):
        alt = f"{genus} {species[:-1]}"
        if alt in data:
            return data[alt]

    # Versuch 2: Einzel-i hinzufügen (manchmal fehlt das zweite i)
    if not species.endswith("ii") and species.endswith("i"):
        alt = f"{genus} {species}i"
        if alt in data:
            return data[alt]

    return None


def lookup(norm_name, data, fuzzy=True):
    """Sucht einen Namen in einem Dictionary, mit Fuzzy-Matching Fallback."""
    if not norm_name:
        return None
    result = data.get(norm_name)
    if result:
        return result
    if fuzzy:
        return try_fuzzy_match(norm_name, data)
    return None


def normalize_boku_value(val):
    """Normalisiert BOKU-Werte: 'i' → 'i', Zahlen als String, '—' für fehlend."""
    if val is None:
        return DASH
    s = str(val).strip()
    if s in ("-", "", "None"):
        return DASH
    return s


def load_json(filepath, label):
    """Lädt eine JSON-Datei, wenn vorhanden. Gibt None zurück, wenn Datei fehlt."""
    if not os.path.exists(filepath):
        print(f"  {label}: Datei nicht gefunden ({filepath}), überspringe.")
        return None
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    print(f"  {label}: {len(data)} Einträge")
    return data


def main():
    EM = DASH  # em dash shortcut

    # 1. Alle Datenquellen laden
    print("[1/7] Lade Flora-Austriaca Detail-Daten...")
    flora_data = load_json(DETAIL_FILE, "Flora-Austriaca")
    if not flora_data:
        print("  ERROR: Flora-Austriaca Daten erforderlich! Abbruch.")
        return

    print("[2/7] Lade BOKU Zeigerwerte...")
    boku_data = load_json(BOKU_FILE, "BOKU")

    print("[3/7] Lade InfoFlora geparste Daten...")
    infoflora_data = load_json(INFOFLORA_FILE, "InfoFlora")

    print("[4/7] Lade i-flora geparste Daten...")
    iflora_data = load_json(IFLORA_FILE, "i-flora")

    print("[5/7] Lade rechtlicher Schutzstatus...")
    schutzstatus_legal = load_json(SCHUTZSTATUS_LEGAL_FILE, "Schutzstatus legal")

    print("[6/7] Lade Rote Liste AT 2022 (Schratt-Ehrendorfer)...")
    rote_liste_2022 = load_json(ROTE_LISTE_2022_FILE, "Rote Liste 2022")

    # 7. Mergen
    print("[7/7] Merge...")
    plants = []
    boku_matched = 0
    infoflora_matched = 0
    iflora_matched = 0
    legal_matched = 0
    rl2022_matched = 0

    for d in flora_data:
        sci_name = d.get("scientificName", "")
        code = generate_code(sci_name)
        if not code:
            continue

        norm_name = normalize_name(sci_name)
        norm_base = normalize_base_name(sci_name)

        # --- BOKU (Ellenberg numerisch) ---
        boku = None
        if boku_data:
            boku = lookup(norm_name, boku_data)
            if not boku and norm_base != norm_name:
                boku = lookup(norm_base, boku_data)

        if boku:
            boku_matched += 1
            ell_L = normalize_boku_value(boku.get("ellenberg_L"))
            ell_T = normalize_boku_value(boku.get("ellenberg_T"))
            ell_K = normalize_boku_value(boku.get("ellenberg_K"))
            ell_F = normalize_boku_value(boku.get("ellenberg_F"))
            ell_R = normalize_boku_value(boku.get("ellenberg_R"))
            ell_N = normalize_boku_value(boku.get("ellenberg_N"))
            ell_S = normalize_boku_value(boku.get("ellenberg_S"))
        else:
            ell_L = ell_T = ell_K = ell_F = ell_R = ell_N = ell_S = EM

        # --- InfoFlora (Landolt numerisch, Lebensform, etc.) ---
        infoflora = None
        if infoflora_data:
            infoflora = lookup(norm_name, infoflora_data)
            if not infoflora and norm_base != norm_name:
                infoflora = lookup(norm_base, infoflora_data)

        if infoflora:
            infoflora_matched += 1
            landolt_num_F = infoflora.get("landolt_F", EM)
            landolt_num_L = infoflora.get("landolt_L", EM)
            landolt_num_R = infoflora.get("landolt_R", EM)
            landolt_num_T = infoflora.get("landolt_T", EM)
            landolt_num_N = infoflora.get("landolt_N", EM)
            landolt_num_K = infoflora.get("landolt_K", EM)
            landolt_num_S = infoflora.get("landolt_S", EM)
            lebensform = infoflora.get("lebensform", EM)
            lebensraum = infoflora.get("lebensraum", EM)
            roteListeCH = infoflora.get("roteListeCH", EM)
            schutzstatusCH = infoflora.get("schutzstatusCH", EM)
            bluetezeit = infoflora.get("bluetezeit", EM)
            verbreitungGlobal = infoflora.get("verbreitungGlobal", EM)
        else:
            landolt_num_F = landolt_num_L = landolt_num_R = EM
            landolt_num_T = landolt_num_N = landolt_num_K = landolt_num_S = EM
            lebensform = EM
            lebensraum = EM
            roteListeCH = EM
            schutzstatusCH = EM
            bluetezeit = EM
            verbreitungGlobal = EM

        # --- i-flora (Synonyme, Status, Verbreitung Europa) ---
        iflora = None
        if iflora_data:
            iflora = lookup(norm_name, iflora_data)
            if not iflora and norm_base != norm_name:
                iflora = lookup(norm_base, iflora_data)

        if iflora:
            iflora_matched += 1
            # Nutze i-flora Synonyme, wenn Flora-Austriaca keine hat
            iflora_synonyms = iflora.get("synonyms", EM)
            status = iflora.get("status", EM)
            verbreitungEuropa = iflora.get("verbreitungEuropa", EM)
        else:
            iflora_synonyms = EM
            status = EM
            verbreitungEuropa = EM

        # Synonyme: bevorzugt Flora-Austriaca, Fallback i-flora
        flora_synonyms = d.get("synonyms", EM)
        synonyms = flora_synonyms if flora_synonyms and flora_synonyms != EM else iflora_synonyms

        # --- Rechtlicher Schutzstatus (FFH, Berner Konvention, CITES) ---
        ffh_status = EM
        ffh_priority = False
        berner_status = EM
        cites_status = EM
        if schutzstatus_legal:
            legal = schutzstatus_legal.get(sci_name)
            if not legal and norm_base != norm_name:
                # Try base name for subspecies
                for legal_name, legal_info in schutzstatus_legal.items():
                    if normalize_name(legal_name) == norm_base:
                        legal = legal_info
                        break
            if legal:
                legal_matched += 1
                ffh_status = legal.get("ffh", EM)
                ffh_priority = legal.get("ffhPriority", False)
                berner_status = legal.get("berner", EM)
                cites_status = legal.get("cites", EM)

        # --- Rote Liste AT 2022 (Schratt-Ehrendorfer, IUCN) ---
        rote_liste_at_2022 = EM
        if rote_liste_2022:
            rl2022_val = lookup(norm_name, rote_liste_2022)
            if not rl2022_val and norm_base != norm_name:
                rl2022_val = lookup(norm_base, rote_liste_2022)
            if rl2022_val:
                rote_liste_at_2022 = rl2022_val
                rl2022_matched += 1

        # --- _sources: Quelle pro Feld für App-Anzeige ---
        # Source-IDs müssen mit SOURCES in js/sources.js übereinstimmen
        # Wichtig: Wissenschaftliche Originalquelle angeben, nicht die Bezugsquelle
        sources = {}
        # Flora-Austriaca (Basis: Taxonomie, Status, Ökologie)
        for k in ("code", "scientificName", "author", "family", "genus",
                   "germanName", "synonyms", "edvCode", "schutzStatus",
                   "schutzStatusBL", "verbreitungAT",
                   "ausbreitung", "weidevertr", "trittvertr", "futterwert",
                   "mahdvertr", "auslaeufer", "wurzeltiefe", "samenbank",
                   "bienenfutter"):
            sources[k] = "floraAustriaca"
        # Niklfeld (1999) – Rote Liste via Flora-Austriaca
        sources["roteListeAT"] = "niklfeld1999"
        # Landolt (1977) – Text-Zeigerwerte via Flora-Austriaca
        for k in ("landolt_F", "landolt_R", "landolt_N", "landolt_L",
                   "landolt_T", "landolt_K", "landolt_S"):
            sources[k] = "landolt1977"
        # Ellenberg (1992) – Text-Zeigerwerte via Flora-Austriaca
        for k in ("ellenberg_F", "ellenberg_R", "ellenberg_L",
                   "ellenberg_N", "ellenberg_T"):
            sources[k] = "ellenberg1992"
        # Mucina/Grabherr (1993) – Pflanzengesellschaften via Flora-Austriaca
        for k in ("kennart", "trennart", "begleitart"):
            sources[k] = "mucina1993"
        # BOKU / Karrer (2024)
        if boku:
            for k in ("ell_L", "ell_T", "ell_K", "ell_F", "ell_R", "ell_N", "ell_S"):
                sources[k] = "karrer2024"
        # Landolt et al. (2010) – numerische Werte via InfoFlora
        if infoflora:
            for k in ("landolt_num_F", "landolt_num_L", "landolt_num_R",
                       "landolt_num_T", "landolt_num_N", "landolt_num_K", "landolt_num_S"):
                sources[k] = "landolt2010"
            # InfoFlora-spezifische Felder (nicht Landolt)
            for k in ("lebensform", "lebensraum", "roteListeCH",
                       "schutzstatusCH", "bluetezeit", "verbreitungGlobal"):
                sources[k] = "infoFlora"
        # i-flora
        if iflora:
            for k in ("status", "verbreitungEuropa"):
                sources[k] = "iflora"
            # Wenn Synonyme von i-flora kommen (nicht von Flora-Austriaca)
            if synonyms is iflora_synonyms and (not flora_synonyms or flora_synonyms == EM):
                sources["synonyms"] = "iflora"
        # Rechtlicher Schutzstatus
        if ffh_status != EM:
            sources["ffhAnhangLegal"] = "ffhRichtlinie"
            sources["ffhPrioritaet"] = "ffhRichtlinie"
        if berner_status != EM:
            sources["bernerKonvention"] = "bernerKonvention"
        if cites_status != EM:
            sources["citesAnhang"] = "cites"
        # Rote Liste AT 2022
        if rote_liste_at_2022 != EM:
            sources["roteListeAT2022"] = "schrattEhrendorfer2022"

        plant = {
            # Taxonomie
            "code": code,
            "scientificName": sci_name,
            "author": d.get("author", ""),
            "family": d.get("family", ""),
            "genus": sci_name.split()[0] if sci_name else "",
            "germanName": d.get("germanName", ""),
            "synonyms": synonyms,
            "edvCode": d.get("edvCode", ""),
            # Schutz & Gefährdung
            "schutzStatus": d.get("schutzStatus", {}),
            "roteListeAT": d.get("roteListeAT", EM),
            "roteListeAT2022": rote_liste_at_2022,
            "roteListeCH": roteListeCH,
            "schutzstatusCH": schutzstatusCH,
            "ffhAnhang": EM,
            "ffhAnhangLegal": ffh_status,
            "ffhPrioritaet": ffh_priority,
            "bernerKonvention": berner_status,
            "citesAnhang": cites_status,
            # Landolt (Text aus Flora-Austriaca)
            "landolt_F": d.get("landolt_F", EM),
            "landolt_R": d.get("landolt_R", EM),
            "landolt_N": d.get("landolt_N", EM),
            "landolt_L": d.get("landolt_L", EM),
            "landolt_T": EM,
            "landolt_K": EM,
            "landolt_S": EM,
            # Landolt (numerisch aus InfoFlora)
            "landolt_num_F": landolt_num_F,
            "landolt_num_L": landolt_num_L,
            "landolt_num_R": landolt_num_R,
            "landolt_num_T": landolt_num_T,
            "landolt_num_N": landolt_num_N,
            "landolt_num_K": landolt_num_K,
            "landolt_num_S": landolt_num_S,
            # Ellenberg numerisch (Karrer 2024 / BOKU)
            "ell_L": ell_L,
            "ell_T": ell_T,
            "ell_K": ell_K,
            "ell_F": ell_F,
            "ell_R": ell_R,
            "ell_N": ell_N,
            "ell_S": ell_S,
            # Ellenberg Text (Flora-Austriaca)
            "ellenberg_F": d.get("ellenberg_F", EM),
            "ellenberg_R": d.get("ellenberg_R", EM),
            "ellenberg_L": d.get("ellenberg_L", EM),
            "ellenberg_N": d.get("ellenberg_N", EM),
            "ellenberg_T": d.get("ellenberg_T", EM),
            # Vegetation / Soziologie
            "kennart": d.get("kennart", EM),
            "trennart": d.get("trennart", EM),
            "begleitart": d.get("begleitart", EM),
            "lebensform": lebensform,
            "lebensraum": lebensraum,
            # Ökologie
            "ausbreitung": d.get("ausbreitung", EM),
            "weidevertr": d.get("weidevertr", EM),
            "trittvertr": d.get("trittvertr", EM),
            "futterwert": d.get("futterwert", EM),
            "mahdvertr": d.get("mahdvertr", EM),
            "auslaeufer": d.get("auslaeufer", EM),
            "wurzeltiefe": d.get("wurzeltiefe", EM),
            "samenbank": d.get("samenbank", EM),
            "bienenfutter": d.get("bienenfutter", EM),
            "bluetezeit": bluetezeit,
            "status": status,
            # Verbreitung
            "verbreitungAT": d.get("verbreitungAT", EM),
            "verbreitungGlobal": verbreitungGlobal,
            "verbreitungEuropa": verbreitungEuropa,
            # Quellen-Zuordnung (für App-Anzeige)
            "_sources": sources,
        }
        plants.append(plant)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(plants, f, ensure_ascii=False, separators=(",", ":"))

    total = len(plants)
    print(f"\nFertig!")
    print(f"  Gesamt: {total} Pflanzen")
    if boku_data:
        pct = boku_matched * 100 // total if total else 0
        print(f"  BOKU gematcht: {boku_matched} ({pct}%)")
    if infoflora_data:
        pct = infoflora_matched * 100 // total if total else 0
        print(f"  InfoFlora gematcht: {infoflora_matched} ({pct}%)")
    if iflora_data:
        pct = iflora_matched * 100 // total if total else 0
        print(f"  i-flora gematcht: {iflora_matched} ({pct}%)")
    if schutzstatus_legal:
        pct = legal_matched * 100 // total if total else 0
        print(f"  Schutzstatus legal gematcht: {legal_matched} ({pct}%)")
    if rote_liste_2022:
        pct = rl2022_matched * 100 // total if total else 0
        print(f"  Rote Liste 2022 gematcht: {rl2022_matched} ({pct}%)")
    print(f"  Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
