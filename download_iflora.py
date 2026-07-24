#!/usr/bin/env python3
"""
Download-Script für i-flora.com

Lädt Rohdaten in zwei Phasen:
1. Suche: Alle Arten über die Suchseite finden (POST mit TYPO3-Tokens)
   → data/raw/iflora/species_list.json
2. HTML-Seiten: Für jede Art den Steckbrief herunterladen
   → data/raw/iflora/pages/<slug>.html

Die Detail-Seiten enthalten: Taxonomie (Synonyme, verwandte Arten),
Lebensraum, Verbreitung, Status (einheimisch/neophytisch).

Quelle: https://www.i-flora.com/steckbriefe/suche-nach-arten.html
Detail: https://www.i-flora.com/steckbriefe/suche-nach-arten/art/show/<slug>.html

Das Parsing erfolgt separat in parse_iflora.py.
"""

import json
import os
import re
import time
import urllib.request
import urllib.parse
from html import unescape

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
RAW_DIR = os.path.join(DATA_DIR, "raw", "iflora")
PAGES_DIR = os.path.join(RAW_DIR, "pages")
os.makedirs(PAGES_DIR, exist_ok=True)

BASE_URL = "https://www.i-flora.com"
SEARCH_URL = f"{BASE_URL}/steckbriefe/suche-nach-arten.html"


def fetch_url(url, retries=3, delay=1, cookies=None, data=None):
    """Lädt eine URL herunter (GET oder POST) und gibt den Inhalt als String zurück."""
    for attempt in range(retries):
        try:
            headers = {"User-Agent": "Mozilla/5.0 (PflanzenInfo Research Bot)"}
            if cookies:
                headers["Cookie"] = cookies
            if data:
                headers["Content-Type"] = "application/x-www-form-urlencoded"

            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                content = resp.read().decode("utf-8", errors="replace")
                resp_cookies = resp.headers.get("Set-Cookie", "")
                return content, resp_cookies
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
            else:
                print(f"  ERROR fetching {url}: {e}")
                return None, None


def search_species(query):
    """
    Sucht nach Arten auf i-flora.com.
    Gibt eine Liste von (slug, name) zurück.
    """
    # Step 1: GET search page to get CSRF tokens
    html, cookies = fetch_url(SEARCH_URL)
    if not html:
        return []

    # Extract hidden form fields
    hidden_fields = {}
    for match in re.finditer(r'<input\s+type="hidden"\s+name="([^"]+)"\s+value="([^"]*)"', html):
        name = unescape(match.group(1))
        value = unescape(match.group(2))
        hidden_fields[name] = value

    # Add search term
    hidden_fields["tx_iflora_listtax[filter][fulltext]"] = query

    # Step 2: POST search
    post_data = urllib.parse.urlencode(hidden_fields).encode()
    result, _ = fetch_url(SEARCH_URL, cookies=cookies, data=post_data)
    if not result:
        return []

    # Extract species links: steckbriefe/suche-nach-arten/art/show/<slug>.html
    pattern = r'href="(steckbriefe/suche-nach-arten/art/show/([^"]+))"'
    matches = re.findall(pattern, result)

    seen = set()
    species = []
    for href, slug in matches:
        # Strip .html suffix from slug for clean filenames
        slug = slug.removesuffix(".html")
        if slug not in seen:
            seen.add(slug)
            species.append({"slug": slug, "url": f"{BASE_URL}/{href}"})
    return species


def download_all_species():
    """
    Phase 1: Alle Arten durch systematische Suche finden.
    i-flora hat ~3000 Arten. Wir suchen nach jedem Buchstaben a-z
    und sammeln alle gefundenen Arten.
    """
    list_file = os.path.join(RAW_DIR, "species_list.json")
    if os.path.exists(list_file):
        with open(list_file, "r", encoding="utf-8") as f:
            species = json.load(f)
        print(f"[Phase 1] Artenliste: {len(species)} Arten (cached)")
        return species

    print("[Phase 1] Suche alle Arten (Gattungs-Namen)...")
    all_species = {}
    import string

    # Use genus names from Flora-Austriaca species list for targeted search
    # i-flora requires min. 3 characters, so single letters don't work
    genus_file = os.path.join(DATA_DIR, "species_list.json")
    if os.path.exists(genus_file):
        with open(genus_file, "r", encoding="utf-8") as f:
            flora_species = json.load(f)
        genera = sorted(set(
            s.get("scientificName", "").split()[0]
            for s in flora_species
            if s.get("scientificName", "").strip()
        ))
        search_terms = genera
        print(f"  {len(genera)} Gattungen aus Flora-Austriaca geladen")
    else:
        # Fallback: 3-letter combinations (17576 searches, slower)
        search_terms = [a + b + c for a in string.ascii_lowercase
                        for b in string.ascii_lowercase
                        for c in string.ascii_lowercase]

    for term in search_terms:
        results = search_species(term)
        for r in results:
            slug = r["slug"]
            if slug not in all_species:
                # Parse slug to scientific name: "abies-alba" → "Abies alba"
                parts = slug.split("-")
                if len(parts) >= 2:
                    sci_name = f"{parts[0].capitalize()} {' '.join(parts[1:])}"
                else:
                    sci_name = slug.capitalize()
                all_species[slug] = {
                    "slug": slug,
                    "scientificName": sci_name,
                    "url": r["url"],
                }
        print(f"  Suche '{term}': {len(results)} gefunden (total unique: {len(all_species)})", flush=True)
        time.sleep(0.5)

    species = list(all_species.values())
    with open(list_file, "w", encoding="utf-8") as f:
        json.dump(species, f, ensure_ascii=False, indent=2)
    print(f"  Gespeichert: {len(species)} Arten → {list_file}")
    return species


def download_detail_pages(species_list):
    """
    Phase 2: Für jede Art die HTML-Detail-Seite herunterladen.
    """
    print(f"[Phase 2] Lade Detail-Seiten ({len(species_list)} Arten)...")

    done = 0
    failed = 0

    for i, species in enumerate(species_list):
        slug = species["slug"]
        page_file = os.path.join(PAGES_DIR, f"{slug}.html")

        if os.path.exists(page_file) and os.path.getsize(page_file) > 1000:
            done += 1
            continue

        html, _ = fetch_url(species["url"])
        if html and len(html) > 1000:
            with open(page_file, "w", encoding="utf-8") as f:
                f.write(html)
            done += 1
        else:
            failed += 1

        if (i + 1) % 100 == 0:
            pct = (i + 1) * 100 // len(species_list)
            print(f"  {i+1}/{len(species_list)} ({pct}%) - OK: {done}, Failed: {failed}", flush=True)

        time.sleep(0.3)

    print(f"  Fertig: {done} OK, {failed} Failed")


def main():
    print("=" * 60)
    print("i-flora.com Downloader")
    print("=" * 60, flush=True)

    # Phase 1: Artenliste
    species = download_all_species()

    # Phase 2: Detail-Seiten
    download_detail_pages(species)

    print(f"\nFertig! Rohdaten in {RAW_DIR}/", flush=True)


if __name__ == "__main__":
    main()
