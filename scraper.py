#!/usr/bin/env python3
"""
Scraper für Flora-Austriaca.at
Lädt die komplette Artenliste und für jede Art die Detail-Seite
mit allen ökologischen Daten (Schutzstatus, Zeigerwerte, Soziologie, etc.).

Output: data/flora_austriaca_full.json
"""

import json
import os
import re
import time
import urllib.request
from html import unescape

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(DATA_DIR, exist_ok=True)
BASE_URL = "https://www.flora-austriaca.at"

def fetch_url(url, retries=3, delay=1):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': 'Mozilla/5.0 (PflanzenInfo Research Bot)'
            })
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode('utf-8', errors='replace')
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
            else:
                print(f"  ERROR fetching {url}: {e}")
                return None

def clean_text(text):
    if not text:
        return ''
    text = text.replace('verbindung', '').strip()
    text = re.sub(r'\s+', ' ', text).strip()
    text = text.rstrip(',').strip()
    return text

def strip_tags(html_text):
    html_text = re.sub(r'<script[^>]*>.*?</script>', '', html_text, flags=re.DOTALL)
    html_text = re.sub(r'<style[^>]*>.*?</style>', '', html_text, flags=re.DOTALL)
    html_text = re.sub(r'<br\s*/?>', '\n', html_text, flags=re.IGNORECASE)
    html_text = re.sub(r'<[^>]+>', '', html_text)
    html_text = unescape(html_text)
    return html_text

def fetch_species_list():
    all_species = {}
    for letter in 'abcdefghijklmnopqrstuvwxyz':
        url = f"{BASE_URL}/suche.php?suche_gattung={letter}&suche_art=&suche_deutsch=&filter=alle"
        html = fetch_url(url)
        if not html:
            continue
        pattern = r'detail\.php\?edv_code=(\d+)"[^>]*>([^<]+)</a></td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>'
        matches = re.findall(pattern, html)
        for edv_code, sci_name, author, german, family in matches:
            edv_code = edv_code.strip()
            if edv_code not in all_species:
                all_species[edv_code] = {
                    'edvCode': edv_code,
                    'scientificName': unescape(sci_name.strip()),
                    'author': unescape(author.strip()),
                    'germanName': unescape(german.strip()),
                    'family': unescape(family.strip()),
                }
        print(f"  Letter '{letter}': {len(matches)} (total unique: {len(all_species)})", flush=True)
        time.sleep(0.3)
    return list(all_species.values())

def parse_detail_page(html, species):
    """Parse detail page by extracting content between <p class="text1">LABEL: </p> tags."""
    result = dict(species)

    # Find the soz_liste div
    match = re.search(r'<div class="soz_liste">(.*?)</div>\s*<div class="rebe">', html, re.DOTALL)
    if not match:
        match = re.search(r'<div class="soz_liste">(.*?)(?:</div>\s*</div>|$)', html, re.DOTALL)
    if not match:
        return result

    content = match.group(1)

    # Split content by <p class="text1"> tags
    # Each <p class="text1">LABEL: </p> is followed by content until the next <p class="text1"> or end
    parts = re.split(r'(<p class="text1">[^<]*</p>)', content)

    # parts alternates: [before_first, label1, content1, label2, content2, ...]
    sections = {}
    i = 1
    while i < len(parts):
        label_html = parts[i]
        # Extract label text from <p class="text1">LABEL: </p>
        label_match = re.match(r'<p class="text1">(.*?):\s*</p>', label_html)
        if label_match:
            label = unescape(label_match.group(1).strip())
            # Content is everything until the next <p class="text1">
            content_parts = []
            j = i + 1
            while j < len(parts) and not parts[j].startswith('<p class="text1">'):
                content_parts.append(parts[j])
                j += 1
            raw_content = ''.join(content_parts)
            # Strip tags from content
            text_content = strip_tags(raw_content).strip()
            sections[label] = text_content
            i = j
        else:
            i += 1

    # ---- Map to data model ----
    result['synonyms'] = clean_text(sections.get('Synonyme', '')) or '\u2014'
    result['kennart'] = clean_text(sections.get('Kennart des', '')) or '\u2014'
    result['trennart'] = clean_text(sections.get('Trennart des', '')) or '\u2014'
    result['begleitart'] = clean_text(sections.get('Begleitart des', '')) or '\u2014'

    # Rote Liste - remove the disclaimer line, keep the actual value
    rl = sections.get('Rote Liste Niklfeld (1999)', '')
    # Remove "(Alle Angaben ohne Gewähr)" and empty lines
    rl = re.sub(r'\(Alle Angaben ohne Gew[äa]hr\)', '', rl)
    rl = re.sub(r'\n\s*\n', '\n', rl).strip()
    rl = clean_text(rl)
    result['roteListeAT'] = rl or '\u2014'

    result['ausbreitung'] = clean_text(sections.get('Ausbreitungsart', '')) or '\u2014'
    result['weidevertr'] = clean_text(sections.get('Weidevertr\u00e4glichkeit', '')) or '\u2014'
    result['trittvertr'] = clean_text(sections.get('Trittvertr\u00e4glichkeit', '')) or '\u2014'
    result['futterwert'] = clean_text(sections.get('Futterwert', '')) or '\u2014'
    result['mahdvertr'] = clean_text(sections.get('Mahdvertr\u00e4glichkeit', '')) or '\u2014'
    result['auslaeufer'] = clean_text(sections.get('Ausl\u00e4ufer, Rhizome und Kriechtriebe', '')) or '\u2014'
    result['wurzeltiefe'] = clean_text(sections.get('Wurzeltiefe', '')) or '\u2014'
    result['samenbank'] = clean_text(sections.get('Samenbank-Typ', '')) or '\u2014'

    # Bienenfutterpflanze - remove disclaimer
    bienen = clean_text(sections.get('Bienenfutterpflanze', ''))
    if '0 = kein' in bienen:
        # Remove the disclaimer line, keep the actual data
        bienen = re.sub(r'\(0 = kein.*?\)', '', bienen).strip()
    result['bienenfutter'] = bienen or '\u2014'

    result['verbreitungAT'] = clean_text(sections.get('Verbreitung in \u00d6sterreich', '')) or '\u2014'

    # Schutzstatus table
    result['schutzStatus'] = parse_schutz_table(html)

    # Ellenberg
    ell_text = sections.get('Zeigerwerte Ellenberg (1992)', '')
    result.update(parse_ellenberg(ell_text))

    # Landolt - note: the website has a typo with double closing parenthesis
    land_text = sections.get('Zeigerwerte Landolt (1977))', '') or sections.get('Zeigerwerte Landolt (1977)', '')
    result.update(parse_landolt(land_text))

    return result

def parse_schutz_table(html):
    status = {}
    match = re.search(r'<table class="schutz"[^>]*>(.*?)</table>', html, re.DOTALL)
    if not match:
        return status
    table_html = match.group(1)
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table_html, re.DOTALL)
    if len(rows) < 3:
        return status
    laender = re.findall(r'<td[^>]*>([^<]+)</td>', rows[0])
    laender = [unescape(l.strip()) for l in laender]
    values = re.findall(r'<td[^>]*>([^<]*)</td>', rows[2])
    values = [unescape(v.strip()) for v in values]
    for i, land in enumerate(laender):
        if i < len(values):
            status[land] = values[i]
    return status

def parse_ellenberg(text):
    """Parse Ellenberg Zeigerwerte from text. Each value is on the same line as the label."""
    result = {}
    for label, key in [('Feuchte', 'ellenberg_F'), ('Reaktion', 'ellenberg_R'),
                       ('Licht', 'ellenberg_L'), ('Stickstoff', 'ellenberg_N'),
                       ('Temperatur', 'ellenberg_T')]:
        # Match "Label: value" on the same line (no crossing newlines)
        match = re.search(rf'{label}:[ \t]*([^\n]*)', text)
        val = clean_text(match.group(1)) if match else ''
        result[key] = val or '\u2014'
    return result


def parse_landolt(text):
    """Parse Landolt Zeigerwerte from text. Each value is on the same line as the label."""
    result = {}
    for label, key in [('Licht', 'landolt_L'), ('Feuchte', 'landolt_F'),
                       ('Stickstoff', 'landolt_N'), ('Reaktion', 'landolt_R')]:
        match = re.search(rf'{label}:[ \t]*([^\n]*)', text)
        val = clean_text(match.group(1)) if match else ''
        if len(val) > 200:
            val = val[:200] + '...'
        result[key] = val or '\u2014'
    return result

def generate_code(scientific_name):
    parts = scientific_name.split()
    if len(parts) < 2:
        return ''
    genus = parts[0][:3]
    species = parts[1][:3]
    code = (genus + species).lower()
    return code[0].upper() + code[1:]

def main():
    print("=" * 60)
    print("Flora-Austriaca.at Scraper")
    print("=" * 60, flush=True)

    # Step 1: Species list
    list_file = os.path.join(DATA_DIR, "species_list.json")
    if os.path.exists(list_file):
        with open(list_file, 'r', encoding='utf-8') as f:
            species_list = json.load(f)
        print(f"[1/3] Artenliste: {len(species_list)} Arten (cached)", flush=True)
    else:
        print("[1/3] Lade Artenliste...", flush=True)
        species_list = fetch_species_list()
        with open(list_file, 'w', encoding='utf-8') as f:
            json.dump(species_list, f, ensure_ascii=False, indent=2)
        print(f"  Gespeichert: {len(species_list)} Arten", flush=True)

    # Step 2: Detail pages
    detail_file = os.path.join(DATA_DIR, "flora_austriaca_detail.json")
    if os.path.exists(detail_file):
        with open(detail_file, 'r', encoding='utf-8') as f:
            all_details = json.load(f)
        print(f"[2/3] Detail-Daten: {len(all_details)} bereits geladen", flush=True)
    else:
        all_details = []

    done_codes = {d['edvCode'] for d in all_details}
    remaining = [s for s in species_list if s['edvCode'] not in done_codes]
    print(f"  Noch zu laden: {len(remaining)} Arten", flush=True)

    if remaining:
        batch_size = 50
        for i, species in enumerate(remaining):
            url = f"{BASE_URL}/detail.php?edv_code={species['edvCode']}"
            html = fetch_url(url)
            if html:
                try:
                    detail = parse_detail_page(html, species)
                    all_details.append(detail)
                except Exception as e:
                    print(f"  ERROR {species['edvCode']}: {e}", flush=True)
                    all_details.append(species)

            if (i + 1) % 10 == 0:
                pct = (i + 1) * 100 // len(remaining)
                print(f"  {i+1}/{len(remaining)} ({pct}%) - Total: {len(all_details)}", flush=True)

            if (i + 1) % batch_size == 0:
                with open(detail_file, 'w', encoding='utf-8') as f:
                    json.dump(all_details, f, ensure_ascii=False, indent=2)

            time.sleep(0.3)

        with open(detail_file, 'w', encoding='utf-8') as f:
            json.dump(all_details, f, ensure_ascii=False, indent=2)

    print(f"  Detail-Daten: {len(all_details)} Arten", flush=True)

    # Step 3: Convert to app format
    print("[3/3] Konvertiere...", flush=True)
    plants = []
    for d in all_details:
        code = generate_code(d.get('scientificName', ''))
        if not code:
            continue
        plant = {
            'code': code,
            'scientificName': d.get('scientificName', ''),
            'author': d.get('author', ''),
            'family': d.get('family', ''),
            'genus': d.get('scientificName', '').split()[0] if d.get('scientificName') else '',
            'germanName': d.get('germanName', ''),
            'synonyms': d.get('synonyms', '\u2014'),
            'edvCode': d.get('edvCode', ''),
            'schutzStatus': d.get('schutzStatus', {}),
            'roteListeAT': d.get('roteListeAT', '\u2014'),
            'ffhAnhang': '\u2014',
            'landolt_F': d.get('landolt_F', '\u2014'),
            'landolt_R': d.get('landolt_R', '\u2014'),
            'landolt_N': d.get('landolt_N', '\u2014'),
            'landolt_L': d.get('landolt_L', '\u2014'),
            'landolt_T': '\u2014',
            'landolt_K': '\u2014',
            'landolt_S': '\u2014',
            'ellenberg_F': d.get('ellenberg_F', '\u2014'),
            'ellenberg_R': d.get('ellenberg_R', '\u2014'),
            'ellenberg_L': d.get('ellenberg_L', '\u2014'),
            'ellenberg_N': d.get('ellenberg_N', '\u2014'),
            'ellenberg_T': d.get('ellenberg_T', '\u2014'),
            'kennart': d.get('kennart', '\u2014'),
            'trennart': d.get('trennart', '\u2014'),
            'begleitart': d.get('begleitart', '\u2014'),
            'ausbreitung': d.get('ausbreitung', '\u2014'),
            'weidevertr': d.get('weidevertr', '\u2014'),
            'trittvertr': d.get('trittvertr', '\u2014'),
            'futterwert': d.get('futterwert', '\u2014'),
            'mahdvertr': d.get('mahdvertr', '\u2014'),
            'auslaeufer': d.get('auslaeufer', '\u2014'),
            'wurzeltiefe': d.get('wurzeltiefe', '\u2014'),
            'samenbank': d.get('samenbank', '\u2014'),
            'bienenfutter': d.get('bienenfutter', '\u2014'),
            'verbreitungAT': d.get('verbreitungAT', '\u2014'),
        }
        plants.append(plant)

    output_file = os.path.join(DATA_DIR, "flora_austriaca_full.json")
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(plants, f, ensure_ascii=False, indent=2)

    print(f"\nFertig! {len(plants)} Pflanzen -> {output_file}", flush=True)

if __name__ == '__main__':
    main()
