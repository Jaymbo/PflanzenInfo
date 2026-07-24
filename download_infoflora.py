#!/usr/bin/env python3
"""
Download-Script für InfoFlora.ch

Lädt Rohdaten herunter basierend auf der Flora-Austriaca-Artenliste.
Statt die gesamte InfoFlora-API (~190k Arten) abzurufen, generieren wir
Slugs aus den österreichischen Artnamen und laden nur diese Seiten.

→ data/raw/infoflora/pages/<slug>.html

Die Detail-Seiten enthalten: Landolt-Zeigerwerte, Lebensform,
Lebensraum, Rote Liste, Schutzstatus, Blütezeit, Verbreitung.

Quelle: https://www.infoflora.ch/de/flora/<slug>.html

Das Parsing erfolgt separat in parse_infoflora.py.
"""

import json
import os
import re
import time
import urllib.request
import urllib.error

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "data")
RAW_DIR = os.path.join(DATA_DIR, "raw", "infoflora")
PAGES_DIR = os.path.join(RAW_DIR, "pages")
os.makedirs(PAGES_DIR, exist_ok=True)

SITE_BASE = "https://www.infoflora.ch/de/flora"


def fetch_url(url, retries=3, delay=1):
    """Lädt eine URL herunter und gibt den Inhalt als String zurück.
    Gibt None zurück bei 404 (nicht gefunden)."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (PflanzenInfo Research Bot)"
            })
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None  # Art nicht auf InfoFlora
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
            else:
                print(f"  ERROR fetching {url}: {e}")
                return None
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
            else:
                print(f"  ERROR fetching {url}: {e}")
                return None


def generate_slug(sci_name):
    """
    Generiert einen URL-Slug aus einem wissenschaftlichen Namen.
    "Abies alba" → "abies-alba"
    "Aconitum variegatum subsp. paniculatum" → "aconitum-variegatum-subsp-paniculatum"
    """
    # Remove author citations BEFORE lowercasing (authors start with uppercase)
    # "Abies alba Mill." → "Abies alba"
    # "Quercus robur L." → "Quercus robur"
    # Keep "subsp." entries
    slug = sci_name.strip()
    # Remove trailing author: last word starting with uppercase (not "subsp.")
    slug = re.sub(r"\s+(?!subsp\.)[A-Z][a-z]*\.?\s*$", "", slug)
    slug = slug.lower()
    slug = slug.replace(" ", "-").replace(".", "")
    slug = re.sub(r"[^a-z0-9\-]", "", slug)
    return slug


def build_species_list():
    """
    Erstellt die zu ladenden Arten aus der Flora-Austriaca-Artenliste.
    Für Subspecies/Varietäten wird zusätzlich die Basis-Art (ohne subsp./var.)
    hinzugefügt, da InfoFlora meist nur Artniveau-Seiten hat.
    """
    flora_file = os.path.join(DATA_DIR, "species_list.json")
    if not os.path.exists(flora_file):
        print(f"ERROR: {flora_file} nicht gefunden!")
        return []

    with open(flora_file, "r", encoding="utf-8") as f:
        flora_species = json.load(f)

    seen = set()
    species = []
    for s in flora_species:
        sci_name = s.get("scientificName", "").strip()
        if not sci_name:
            continue
        slug = generate_slug(sci_name)
        if slug and slug not in seen:
            seen.add(slug)
            species.append({
                "slug": slug,
                "scientificName": sci_name,
                "url": f"{SITE_BASE}/{slug}.html",
            })

        # Für subsp./var.: auch Basis-Art hinzufügen
        if " subsp. " in sci_name or " var. " in sci_name:
            # "Acer hyrcanum subsp. intermedium" → "Acer hyrcanum"
            base_name = re.split(r" (?:subsp\.|var\.) ", sci_name)[0]
            base_slug = generate_slug(base_name)
            if base_slug and base_slug not in seen:
                seen.add(base_slug)
                species.append({
                    "slug": base_slug,
                    "scientificName": base_name,
                    "url": f"{SITE_BASE}/{base_slug}.html",
                })

    print(f"  {len(species)} eindeutige Slugs aus {len(flora_species)} Arten generiert")
    return species


def download_detail_pages(species_list):
    """
    Lädt für jede Art die HTML-Detail-Seite herunter.
    URL: https://www.infoflora.ch/de/flora/<slug>.html
    """
    print(f"Lade Detail-Seiten ({len(species_list)} Arten)...")

    done = 0
    failed = 0
    not_found = 0

    for i, species in enumerate(species_list):
        slug = species["slug"]
        page_file = os.path.join(PAGES_DIR, f"{slug}.html")

        # Überspringen wenn bereits heruntergeladen
        if os.path.exists(page_file) and os.path.getsize(page_file) > 1000:
            done += 1
            continue

        url = species["url"]
        html = fetch_url(url)

        # InfoFlora gibt 200 mit Fehlerseite zurück, wenn Art nicht gefunden
        if html and len(html) > 1000:
            # Prüfe ob es eine echte Artseite oder eine Fehlerseite ist
            if "wurde nicht gefunden" in html or "Seite nicht gefunden" in html:
                not_found += 1
                # Speichere leere Datei als Marker
                with open(page_file, "w", encoding="utf-8") as f:
                    f.write("")
                continue

            with open(page_file, "w", encoding="utf-8") as f:
                f.write(html)
            done += 1
        else:
            failed += 1

        if (i + 1) % 100 == 0:
            pct = (i + 1) * 100 // len(species_list)
            print(f"  {i+1}/{len(species_list)} ({pct}%) - OK: {done}, NotFound: {not_found}, Failed: {failed}", flush=True)

        time.sleep(0.3)

    print(f"  Fertig: {done} OK, {not_found} NotFound, {failed} Failed")


def main():
    print("=" * 60)
    print("InfoFlora.ch Downloader (Flora-Austriaca-basiert)")
    print("=" * 60, flush=True)

    # Artenliste aus Flora-Austriaca generieren
    print("[Phase 1] Generiere Slugs aus Flora-Austriaca-Artenliste...")
    species = build_species_list()
    if not species:
        print("Keine Arten gefunden, Abbruch.")
        return

    # Speziesliste speichern
    list_file = os.path.join(RAW_DIR, "species_list.json")
    with open(list_file, "w", encoding="utf-8") as f:
        json.dump(species, f, ensure_ascii=False, indent=2)
    print(f"  Gespeichert: {len(species)} Arten → {list_file}")

    # Phase 2: Detail-Seiten herunterladen
    print("")
    print("[Phase 2] Lade Detail-Seiten...")
    download_detail_pages(species)

    print(f"\nFertig! Rohdaten in {RAW_DIR}/", flush=True)


if __name__ == "__main__":
    main()
