#!/usr/bin/env python3
"""
Parse-Script für i-flora.com Rohdaten.

Liest die heruntergeladenen HTML-Seiten aus data/raw/iflora/pages/
und extrahiert:
- Synonyme
- Lebensraum
- Verbreitung (Europa)
- Status (einheimisch/neophytisch)
- Familie, Gattung

Output: data/iflora_parsed.json (Dictionary keyed by scientific name)
"""

import json
import os
import re
from html import unescape

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(SCRIPT_DIR, "data", "raw", "iflora")
PAGES_DIR = os.path.join(RAW_DIR, "pages")
LIST_FILE = os.path.join(RAW_DIR, "species_list.json")
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "data", "iflora_parsed.json")

DASH = "\u2014"


def strip_tags(html_text):
    """Entfernt HTML-Tags und bereinigt Text."""
    html_text = re.sub(r"<script[^>]*>.*?</script>", "", html_text, flags=re.DOTALL)
    html_text = re.sub(r"<style[^>]*>.*?</style>", "", html_text, flags=re.DOTALL)
    html_text = re.sub(r"<br\s*/?>", "\n", html_text, flags=re.IGNORECASE)
    html_text = re.sub(r"<[^>]+>", "", html_text)
    html_text = unescape(html_text)
    return html_text


def parse_taxonomy(html):
    """Extrahiert Familie und Gattung aus der Systematik-Sektion.
    HTML: 'Familie: Pinaceae (Kieferngewächse)<br>Gattung: Abies (Tanne)'"""
    result = {"family": DASH, "genus": DASH}

    # Family
    match = re.search(r"Familie:\s*([^(<\n]+)", html)
    if match:
        result["family"] = strip_tags(match.group(1)).strip()

    # Genus
    match = re.search(r"Gattung:\s*([^(<\n]+)", html)
    if match:
        result["genus"] = strip_tags(match.group(1)).strip()

    return result


def parse_synonyms(html):
    """Extrahiert Synonyme.
    HTML: <h2>Synonyme</h2> ... Abies alba<br/> Abies pectinata<br/> ..."""
    # Find the Synonyme h2 and extract text until next h2
    section = re.search(
        r"<h2>\s*Synonyme\s*</h2>(.*?)(?=<h2|$)",
        html, re.DOTALL
    )
    if not section:
        return DASH

    content = section.group(1)
    # Remove HTML tags, split by <br/>
    text = re.sub(r"<br\s*/?>", "\n", content, flags=re.IGNORECASE)
    text = strip_tags(text)
    # Split into lines, clean up
    synonyms = [line.strip() for line in text.split("\n") if line.strip()]
    # The first entry is often the species name itself - skip it if it matches
    if synonyms:
        return "; ".join(synonyms)
    return DASH


def parse_lebensraum(html):
    """Extrahiert den Lebensraum.
    HTML: <h3>Lebensraum</h3><ul><li><p>Wälder, Gebüsche</p></li>...</ul>"""
    # Find the Lebensraum h3
    section = re.search(
        r"<h3>\s*Lebensraum\s*</h3>(.*?)(?=<h[23]|</div|$)",
        html, re.DOTALL
    )
    if not section:
        return DASH

    content = section.group(1)
    # Extract list items
    items = re.findall(r"<li[^>]*>(.*?)</li>", content, re.DOTALL)
    if items:
        habitats = [strip_tags(item).strip() for item in items]
        habitats = [h for h in habitats if h]
        if habitats:
            return "; ".join(habitats)
    return DASH


def parse_status(html):
    """Extrahiert den floristischen Status.
    HTML (in Ökologie-Tab): <h3>Status</h3><ul><li>einheimisch</li></ul>"""
    # Find the Status h3 in the Ökologie tab (tab5)
    section = re.search(
        r'id="tab5".*?(?=<div class="tab-pane"|$)',
        html, re.DOTALL
    )
    if not section:
        return DASH

    content = section.group(0)
    # Find the Status heading and extract list items
    status_section = re.search(
        r"<h3>\s*Status\s*</h3>(.*?)(?=<h3|$)",
        content, re.DOTALL
    )
    if not status_section:
        return DASH

    items = re.findall(r"<li[^>]*>(.*?)</li>", status_section.group(1), re.DOTALL)
    statuses = [strip_tags(item).strip() for item in items if strip_tags(item).strip()]
    if statuses:
        return "; ".join(statuses)
    return DASH


def parse_verbreitung(html):
    """Extrahiert die Verbreitung in Europa.
    i-flora hat eine Verbreitungskarte. Wir extrahieren den_regions-Text."""
    section = re.search(
        r'id="tab4".*?(?=<div class="tab-pane"|$)',
        html, re.DOTALL
    )
    if not section:
        return DASH

    content = section.group(0)
    # Look for "Verbreitung in Europa" heading and any text after it
    eu_section = re.search(
        r"Verbreitung in Europa.*?(?:<h3>|<hr>|$)",
        content, re.DOTALL
    )
    if eu_section:
        eu_text = strip_tags(eu_section.group(0)).strip()
        eu_text = re.sub(r"\s+", " ", eu_text)
        # Remove the heading itself
        eu_text = eu_text.replace("Verbreitung in Europa", "").strip()
        if eu_text and len(eu_text) > 5:
            return eu_text[:200]
    return DASH


def parse_page(html, species_info):
    """Parst eine i-flora.com HTML-Seite und extrahiert alle Daten."""
    result = {
        "scientificName": species_info["scientificName"],
    }

    # Taxonomie
    tax = parse_taxonomy(html)
    result["family"] = tax["family"]
    result["genus"] = tax["genus"]

    # Synonyme
    result["synonyms"] = parse_synonyms(html)

    # Ökologie
    result["lebensraum"] = parse_lebensraum(html)
    result["status"] = parse_status(html)

    # Verbreitung
    result["verbreitungEuropa"] = parse_verbreitung(html)

    return result


def main():
    print("=" * 60)
    print("i-flora.com Parser")
    print("=" * 60, flush=True)

    # Artenliste laden
    if not os.path.exists(LIST_FILE):
        print(f"ERROR: {LIST_FILE} nicht gefunden. Erst download_iflora.py ausführen!")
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

        if (done + failed) % 200 == 0:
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
        print(f"    Familie: {sample['family']}")
        print(f"    Synonyme: {sample['synonyms'][:80]}")
        print(f"    Lebensraum: {sample['lebensraum'][:80]}")
        print(f"    Status: {sample['status']}")


if __name__ == "__main__":
    main()
