#!/usr/bin/env python3
"""
Parse-Script für InfoFlora.ch Rohdaten.

Liest die heruntergeladenen HTML-Seiten aus data/raw/infoflora/pages/
und extrahiert:
- Landolt-Zeigerwerte (numerisch: F, L, R, T, N, K, S)
- Lebensform (Phanerophyt, Geophyt etc.)
- Lebensraum (nach Delarze 2015)
- Rote Liste (national, IUCN-Status)
- Schutzstatus
- Blütezeit
- Verbreitung (Schweiz + global)

Output: data/infoflora_parsed.json (Dictionary keyed by scientific name)
"""

import json
import os
import re
from html import unescape

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(SCRIPT_DIR, "data", "raw", "infoflora")
PAGES_DIR = os.path.join(RAW_DIR, "pages")
LIST_FILE = os.path.join(RAW_DIR, "species_list.json")
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "data", "infoflora_parsed.json")


def strip_tags(html_text):
    """Entfernt HTML-Tags und bereinigt Text."""
    html_text = re.sub(r"<script[^>]*>.*?</script>", "", html_text, flags=re.DOTALL)
    html_text = re.sub(r"<style[^>]*>.*?</style>", "", html_text, flags=re.DOTALL)
    html_text = re.sub(r"<br\s*/?>", "\n", html_text, flags=re.IGNORECASE)
    # Remove complete tags including their attributes (handles > inside attribute values)
    while "<" in html_text:
        start = html_text.find("<")
        end = html_text.find(">", start)
        if end == -1:
            break
        html_text = html_text[:start] + html_text[end + 1:]
    html_text = unescape(html_text)
    return html_text


def extract_cells(row_html):
    """Extrahiert Zellinhalte aus einer HTML-Tabellenzeile.
    Robust gegen > in Attributwerten (z.B. title='pH 6.5->8.5')."""
    cells = []
    i = 0
    while i < len(row_html):
        # Find next <td or <th
        td_match = re.search(r"<t[dh]", row_html[i:])
        if not td_match:
            break
        tag_start = i + td_match.start()
        # Find the end of the opening tag, handling > inside quoted attributes
        pos = i + td_match.end()
        in_quote = None
        while pos < len(row_html):
            ch = row_html[pos]
            if in_quote:
                if ch == in_quote:
                    in_quote = None
            elif ch in ('"', "'"):
                in_quote = ch
            elif ch == ">":
                break
            pos += 1
        if pos >= len(row_html):
            break
        content_start = pos + 1
        # Find closing </td> or </th>
        close_match = re.search(r"</t[dh]>", row_html[content_start:])
        if not close_match:
            break
        content = row_html[content_start:content_start + close_match.start()]
        cells.append(content)
        i = content_start + close_match.end()
    return cells


def parse_landolt_table(html):
    """Extrahiert Landolt-Zeigerwerte aus der HTML-Tabelle."""
    result = {}
    section = re.search(
        r"Ökologische Zeigerwerte nach.*?Landolt.*?<table[^>]*>(.*?)</table>",
        html, re.DOTALL
    )
    if not section:
        return result

    table = section.group(1)
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.DOTALL)

    for row in rows:
        raw_cells = extract_cells(row)
        text_cells = [strip_tags(c).strip() for c in raw_cells]
        text_cells = [re.sub(r"\s+", " ", t) for t in text_cells]

        # Pattern: "Feuchtezahl F" | "4w" | "Lichtzahl L" | "1" | "Salzzeichen" | "—"
        i = 0
        while i < len(text_cells):
            cell = text_cells[i]
            # Match label and value pairs
            for label, key in [
                ("Feuchtezahl F", "F"), ("Lichtzahl L", "L"),
                ("Reaktionszahl R", "R"), ("Temperaturzahl T", "T"),
                ("Nährstoffzahl N", "N"), ("Kontinentalitätszahl K", "K"),
                ("Salzzeichen", "S"),
            ]:
                if label in cell and i + 1 < len(text_cells):
                    val = text_cells[i + 1].strip()
                    if val and val not in ("", "—"):
                        result[key] = val
                    else:
                        result[key] = "—"
                    i += 2
                    break
            else:
                i += 1

    return result


def parse_section(html, section_id, max_chars=500):
    """Extrahiert den Text einer Section anhand ihrer h4-ID."""
    pattern = rf'<h4[^>]*id="{section_id}"[^>]*>(.*?)</h4>(.*?)(?=<h4|<section|</section|$)'
    match = re.search(pattern, html, re.DOTALL)
    if not match:
        return ""
    content = match.group(2)
    text = strip_tags(content).strip()
    text = re.sub(r"\s+", " ", text)
    return text[:max_chars]


def parse_lebensform(html):
    """Extrahiert die Lebensform."""
    text = parse_section(html, "ecology-forms", 200)
    if text:
        # Take first word/phrase (e.g. "Phanerophyt")
        text = text.split(".")[0].strip()
        return text if text else "—"
    return "—"


def parse_lebensraum(html):
    """Extrahiert den Lebensraum nach Delarze.
    Die Habitattabelle steht in der Subsection 'ecology-habitats-typoch'."""
    # Look for the typoch subsection which contains the actual habitat table
    section = re.search(
        r'id="ecology-habitats-typoch"[^>]*>(.*?)</table>',
        html, re.DOTALL
    )
    if not section:
        # Fallback: try the broader ecology-habitats section
        section = re.search(
            r'id="ecology-habitats"[^>]*>(.*?)(?=<h4[^-]|</section|$)',
            html, re.DOTALL
        )
    if not section:
        return "—"
    content = section.group(1)
    # Extract table rows with habitat codes
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", content, re.DOTALL)
    habitats = []
    for row in rows:
        raw_cells = extract_cells(row)
        text_cells = [strip_tags(c).strip() for c in raw_cells]
        text_cells = [re.sub(r"\s+", " ", t) for t in text_cells if t.strip()]
        if text_cells:
            # Join non-empty cells, skip image-only cells
            habitat_text = " ".join(text_cells)
            if habitat_text:
                habitats.append(habitat_text)
    if habitats:
        return "; ".join(habitats[:5])
    return "—"


def parse_rote_liste(html):
    """Extrahiert den IUCN-Status der nationalen Roten Liste.
    HTML: Status IUCN:</strong>&nbsp;Nicht gefährdet + image with LC code."""
    # Extract IUCN code from image filename (e.g. /de/LC.png)
    code_match = re.search(
        r'Status IUCN:.*?/de/([A-Z]{2})\.png',
        html, re.DOTALL
    )
    iucn_code = code_match.group(1) if code_match else ""

    # Extract text description
    text_match = re.search(
        r"Status IUCN:</strong>&nbsp;([^<\n]+)",
        html, re.DOTALL
    )
    if text_match:
        status = strip_tags(text_match.group(1)).strip()
        status = re.sub(r"\s+", " ", status)
        if iucn_code:
            return f"{status} ({iucn_code})"
        return status if status else "—"

    # Fallback: try without the </strong>
    text_match = re.search(
        r"Status IUCN:\s*([^<\n]+)",
        html, re.DOTALL
    )
    if text_match:
        status = strip_tags(text_match.group(1)).strip()
        status = re.sub(r"\s+", " ", status)
        if iucn_code:
            return f"{status} ({iucn_code})"
        return status if status else "—"
    return "—"


def parse_rote_liste_regional(html):
    """Extrahiert regionale Rote-Liste-Status."""
    section = re.search(
        r"Status Rote Liste regional.*?</table>",
        html, re.DOTALL
    )
    if not section:
        return {}
    table = section.group(0)
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.DOTALL)
    result = {}
    for row in rows[1:]:  # Skip header
        raw_cells = extract_cells(row)
        text_cells = [strip_tags(c).strip() for c in raw_cells]
        if len(text_cells) >= 2:
            region = text_cells[0]
            status = text_cells[1]
            if region and status:
                result[region] = status
    return result


def parse_schutzstatus(html):
    """Extrahiert den Schweizer Schutzstatus (kantonal)."""
    section = re.search(
        r"<h4[^>]*>Schutzstatus</h4>(.*?)(?=<h4|</section|$)",
        html, re.DOTALL
    )
    if not section:
        return "—"
    text = strip_tags(section.group(1)).strip()
    text = re.sub(r"\s+", " ", text)
    if "Kein internationaler" in text:
        return "kein"
    # Extract actual protection info
    text = text.split("Disclaimer")[0].strip()
    return text[:200] if text else "—"


def parse_berner_konvention(html):
    """Extrahiert den Berner Konvention Status (Ja/Nein) aus dem Schutzstatus-Bereich."""
    text = strip_tags(html)
    text = re.sub(r"\s+", " ", text)
    match = re.search(r"International\s*\(Berner Konvention\)\s*(Ja|Nein)", text)
    if match:
        return match.group(1)
    return "—"


def parse_bluetezeit(html):
    """Extrahiert die Blütezeit."""
    section = re.search(
        r"<h4[^>]*>Blütezeit.*?</h4>(.*?)(?=<h4|</section|$)",
        html, re.DOTALL
    )
    if not section:
        return "—"
    text = strip_tags(section.group(1)).strip()
    text = re.sub(r"\s+", " ", text)
    return text[:50] if text else "—"


def parse_verbreitung(html):
    """Extrahiert die globale Verbreitung."""
    # Pattern: Verbreitung global ... </h4>\n        Mittel- und südeuropäisch
    section = re.search(
        r"Verbreitung global.*?</h4>\s*([^<\n]+)",
        html, re.DOTALL
    )
    if section:
        text = strip_tags(section.group(1)).strip()
        text = re.sub(r"\s+", " ", text)
        return text if text else "—"
    return "—"


def parse_page(html, species_info):
    """Parst eine InfoFlora HTML-Seite und extrahiert alle Daten."""
    result = {
        "scientificName": species_info["scientificName"],
        "infofloraId": species_info.get("id"),
    }

    # Landolt-Zeigerwerte
    landolt = parse_landolt_table(html)
    result["landolt_F"] = landolt.get("F", "—")
    result["landolt_L"] = landolt.get("L", "—")
    result["landolt_R"] = landolt.get("R", "—")
    result["landolt_T"] = landolt.get("T", "—")
    result["landolt_N"] = landolt.get("N", "—")
    result["landolt_K"] = landolt.get("K", "—")
    result["landolt_S"] = landolt.get("S", "—")

    # Lebensform und Lebensraum
    result["lebensform"] = parse_lebensform(html)
    result["lebensraum"] = parse_lebensraum(html)

    # Rote Liste
    result["roteListeCH"] = parse_rote_liste(html)
    result["roteListeRegional"] = parse_rote_liste_regional(html)

    # Schutzstatus (Schweiz/kantonal)
    result["schutzstatusCH"] = parse_schutzstatus(html)

    # Berner Konvention (internationaler Schutzstatus)
    result["bernerKonvention"] = parse_berner_konvention(html)

    # Blütezeit und Verbreitung
    result["bluetezeit"] = parse_bluetezeit(html)
    result["verbreitungGlobal"] = parse_verbreitung(html)

    return result


def main():
    print("=" * 60)
    print("InfoFlora.ch Parser")
    print("=" * 60, flush=True)

    # Artenliste laden
    if not os.path.exists(LIST_FILE):
        print(f"ERROR: {LIST_FILE} nicht gefunden. Erst download_infoflora.py ausführen!")
        return

    with open(LIST_FILE, "r", encoding="utf-8") as f:
        species_list = json.load(f)
    print(f"Artenliste: {len(species_list)} Arten")

    # Alle HTML-Seiten parsen
    parsed = {}
    done = 0
    failed = 0
    no_file = 0

    for species in species_list:
        slug = species["slug"]
        page_file = os.path.join(PAGES_DIR, f"{slug}.html")

        if not os.path.exists(page_file):
            no_file += 1
            continue

        try:
            with open(page_file, "r", encoding="utf-8") as f:
                html = f.read()
            result = parse_page(html, species)
            key = species["scientificName"].lower()
            parsed[key] = result
            done += 1
        except Exception as e:
            print(f"  ERROR parsing {slug}: {e}")
            failed += 1

        if (done + failed) % 500 == 0:
            print(f"  {done + failed}/{len(species_list)} - OK: {done}, Failed: {failed}", flush=True)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(parsed, f, ensure_ascii=False, indent=2)

    print(f"\nFertig!")
    print(f"  Geparst: {done}")
    print(f"  Fehlgeschlagen: {failed}")
    print(f"  Keine Datei: {no_file}")
    print(f"  Output: {OUTPUT_FILE}")

    # Show a sample
    if parsed:
        sample_key = list(parsed.keys())[0]
        sample = parsed[sample_key]
        print(f"\n  Beispiel: {sample['scientificName']}")
        print(f"    Landolt: F={sample['landolt_F']} L={sample['landolt_L']} R={sample['landolt_R']} "
              f"T={sample['landolt_T']} N={sample['landolt_N']} K={sample['landolt_K']}")
        print(f"    Lebensform: {sample['lebensform']}")
        print(f"    Rote Liste CH: {sample['roteListeCH']}")


if __name__ == "__main__":
    main()
