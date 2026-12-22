# 🌿 PflanzenInfo – Österreichische Pflanzenrecherche

Offline-fähige Web-App zur Recherche von Pflanzen mit Fokus auf Österreich.
Erstellt tabellarische Übersichten, die direkt in Word kopiert werden können.

## Start

```bash
python3 -m http.server 8765
# Dann im Browser: http://localhost:8765
```

> **Hinweis:** Für die "Tabelle kopieren"-Funktion (HTML in Zwischenablage) wird
> ein Server (oder `https://`) benötigt – Browser blockieren die Clipboard-API
> bei `file://`-Öffnung. Die TSV-Kopier-Funktion funktioniert auch ohne Server.

## Funktionen

| Funktion | Beschreibung |
|----------|-------------|
| **Suche** | 6-Buchstaben-Code (3× Gattung + 3× Art, z.B. `Pruavi` = *Prunus avium*) – auch mit Leerzeichen (`cor ave`), umlaut- und tippfehlertolerant – oder Volltextsuche |
| **Auswahl** | Pflanzen per Klick zur Liste hinzufügen/entfernen |
| **Kategorien** | 73 Spalten konfigurierbar: Taxonomie, Schutz & Gefährdung, Zeigerwerte (Landolt/Ellenberg numerisch & textlich), Vegetation, Ökologie, Verbreitung |
| **Ausblenden** | Nicht benötigte Kategorien per 🗑 ausblenden (z.B. Schweizer Rote Liste); jederzeit über „↩ Einblenden“ zurückholen |
| **Sortierung** | Spaltenreihenfolge per Drag & Drop ändern |
| **Profile** | Kategorie-Konfigurationen speichern und wiederverwenden |
| **Tabelle kopieren** | HTML-Tabelle in Zwischenablage → in Word mit Strg+V als formatierte Tabelle einfügen |
| **TSV/CSV** | Alternative Exportformate für Excel |
| **Verlauf** | Letzte 30 Auswahlen/Konfigurationen – mit einem Klick wiederherstellbar |
| **Import/Export** | Pflanzendatenbank als JSON exportieren/importieren, manuell erweiterbar (Merge-Schlüssel: `edvCode`, da `code` nicht eindeutig ist) |
| **Listen / KI-Liste** | Gemeinsame Listen (Standard `ki` + eigene Listen) aus `data/shared_state.json` in die Auswahl laden – befüllt/verwaltet vom MCP-Server `pflanzen_mcp.py` (stdio oder Streamable HTTP – ChatGPT/Claude). Siehe [docs/CHATGPT_ANLEITUNG.md](docs/CHATGPT_ANLEITUNG.md) und [docs/MCP_ANLEITUNG.md](docs/MCP_ANLEITUNG.md) |
| **Gemeinsame Datenbank** | Alle Nutzer können über den MCP-Server Pflanzen, Kategorien/Spalten (z.B. Rote Liste aus PDF), Werte und Listen ergänzen – sofort sichtbar für alle |
| **Quellenangaben** | Jede Information ist mit ihrer Datenquelle verknüpft (Tooltip über Zellen, Legende unter Tabelle) |

## Datenpipeline

### Architektur: Download/Parse-Trennung

Rohe HTML-Daten werden einmal heruntergeladen und lokal gespeichert.
Parsing kann beliebig oft wiederholt werden, ohne erneut herunterzuladen.

### Pipeline ausführen

```bash
# 1. Flora-Austriaca scrapen (Artliste + Detailseiten)
python3 scraper.py

# 2. BOKU Zeigerwerte (Excel → JSON)
python3 boku_zeigerwerte.py

# 3. InfoFlora herunterladen + parsen
python3 download_infoflora.py    # ~3h, 10.250 Seiten
python3 parse_infoflora.py       # → data/infoflora_parsed.json

# 4. i-flora.com herunterladen + parsen
python3 download_iflora.py       # ~2.935 Seiten
python3 parse_iflora.py          # → data/iflora_parsed.json

# 5. Rechtlichen Schutzstatus aufbauen
python3 build_schutzstatus.py    # → data/schutzstatus_legal.json

# 6. Rote Liste 2022 aufbauen
python3 build_rote_liste_2022.py # → data/rote_liste_2022.json

# 7. Alle Quellen mergen
python3 merge_data.py            # → data/flora_austriaca_full.json
```

## Datenquellen

| Quelle | Daten | Skript | Umfang |
|--------|-------|--------|--------|
| **Flora-Austriaca.at** | Artliste, Schutzstatus (Bundesländer), Rote Liste (Niklfeld 1999), Soziologie, Bienenfutter, Ausbreitung, textliche Zeigerwerte | `scraper.py` | 10.233 Arten |
| **BOKU/Karrer (2024)** | Numerische Ellenberg-Werte (L, T, K, F, R, N, S) | `boku_zeigerwerte.py` | 4.904 Arten |
| **Info Flora (CH)** | Numerische Landolt-Werte, Lebensform, Lebensraum (Delarze 2015), IUCN-Status CH, Schutzstatus CH, Blütezeit, globale Verbreitung | `download_infoflora.py` + `parse_infoflora.py` | ~4.300+ Arten (~50% der AT-Arten in CH-Datenbank) |
| **i-flora.com** | Synonyme, Lebensraum, Verbreitung Europa, Status (einheimisch/neophytisch), Familie/Gattung | `download_iflora.py` + `parse_iflora.py` | 2.935 Arten |
| **Rote Liste AT 2022** | IUCN-Kategorien (RE, CR, EN, VU, NT, LC, DD, NE) nach Schratt-Ehrendorfer et al. (2022) | `build_rote_liste_2022.py` | 1.113 Arten |

### Beide Rote-Liste-Systeme koexistieren

- `roteListeAT` — Niklfeld (1999), Skala 0–4 mit regionalen Modifikatoren (z.B. "3r! Pann, n+söVL"). 1.951 Arten.
- `roteListeAT2022` — Schratt-Ehrendorfer (2022), IUCN-Skala (RE, CR, EN, VU, NT, LC, DD, NE). 1.614 Arten im Merge. "ne" = Neophyt (nicht evaluiert).

> **Hinweis zur Rote Liste 2022:** Die Werte wurden aus der Burgenland-Rote-Liste-PDF
> (Referenzspalte RLÖ3) extrahiert, da die Originalpublikation (Stapfia 114) nicht frei
> als strukturierte Daten verfügbar ist. Deckt nur in Burgenland vorkommende Arten ab.

## Datenstruktur

Jede Pflanze in `data/flora_austriaca_full.json` hat ~60 Felder, u.a.:

```json
{
  "code": "Pruavi",
  "scientificName": "Prunus avium",
  "author": "L.",
  "family": "Rosaceae",
  "genus": "Prunus",
  "germanName": "Süß-Kirsche",
  "edvCode": "737010",
  "synonyms": "Cerasus avium",

  "schutzStatusBL": "tg/...",
  "roteListeAT": "3",
  "roteListeAT2022": "LC",
  "ffhAnhangLegal": "—",
  "roteListeCH": "—",
  "schutzstatusCH": "—",

  "ell_L": "7", "ell_T": "5", "ell_K": "3", "ell_F": "4", "ell_R": "x", "ell_N": "x",
  "landolt_F": "3+", "landolt_R": "3", "landolt_N": "3", "landolt_L": "3", "landolt_T": "4", "landolt_K": "3", "landolt_S": "—",
  "landolt_num_F": "3", "landolt_num_L": "4", /* ... numerisch */

  "kennart": "Carpinion betuli (Bd.3, S.128)",
  "lebensform": "Phanerophyt",
  "lebensraum": "Wälder",
  "bluetezeit": "April–Mai",
  "status": "einheimisch",

  "verbreitungAT": "...",
  "verbreitungGlobal": "...",
  "verbreitungEuropa": "...",

  "_sources": {
    "code": "floraAustriaca",
    "roteListeAT2022": "schrattEhrendorfer2022",
    "ell_L": "karrer2024",
    "landolt_num_F": "landolt2010",
    "kennart": "mucina1993"
    // ...
  }
}
```

## Dateien

```
Davina_Projekt/
├── index.html                    # Haupt-HTML
├── css/style.css                 # Styling
├── js/
│   ├── sources.js                # Datenquellen-Definitionen (15 Quellen)
│   ├── categories.js             # Kategorien/Spalten-Definitionen (73 Spalten)
│   ├── data.js                   # Beispieldaten (Fallback)
│   ├── search.js                 # Suchlogik (normalisiert, testbar)
│   └── app.js                    # Anwendungslogik
├── pflanzen_mcp.py               # MCP-Server (stdio & Streamable HTTP) + Web-App-Hosting; gemeinsamer Zustand in data/shared_state.json
├── docs/CHATGPT_ANLEITUNG.md     # Kurzanleitung für Kolleg:innen (ChatGPT-Link eintragen & nutzen)
├── docs/MCP_ANLEITUNG.md         # Technische Einrichtung & Nutzung des MCP-Servers (ChatGPT/Claude, Tunnel/HTTP)
├── deploy/                       # Hosting: Docker, systemd, Caddy-Beispiel, README für eigenen Server
├── Dockerfile / docker-compose.yml
├── scraper.py                    # Flora-Austriaca Scraper
├── boku_zeigerwerte.py           # BOKU Excel → JSON
├── download_infoflora.py         # InfoFlora HTML-Downloader
├── parse_infoflora.py            # InfoFlora HTML → JSON Parser
├── download_iflora.py            # i-flora.com HTML-Downloader
├── parse_iflora.py               # i-flora.com HTML → JSON Parser
├── build_schutzstatus.py         # FFH/Berner/CITES Schutzstatus
├── build_rote_liste_2022.py      # Rote Liste 2022 aus Burgenland-PDF
├── merge_data.py                 # Merged alle Quellen → flora_austriaca_full.json
├── tests/
│   ├── search.test.js            # Tests der Suchlogik (node tests/search.test.js)
│   └── test_pflanzen_mcp.py      # Tests des MCP-Servers (python3 tests/test_pflanzen_mcp.py)
├── data/
│   ├── species_list.json         # 10.233 Arten (Flora-Austriaca)
│   ├── flora_austriaca_detail.json  # Detaildaten aller Arten
│   ├── boku_zeigerwerte.json     # Ellenberg-Werte (numerisch)
│   ├── infoflora_parsed.json     # InfoFlora geparst
│   ├── iflora_parsed.json        # i-flora.com geparst
│   ├── schutzstatus_legal.json   # FFH/Berner/CITES
│   ├── rote_liste_2022.json      # Rote Liste 2022 (IUCN)
│   ├── flora_austriaca_full.json # Finaler Merge (~10.230 Pflanzen, ~28MB)
│   ├── ki_liste.json             # KI-Liste (nicht versioniert, wird von pflanzen_mcp.py angelegt)
│   └── raw/                      # Rohe HTML-Seiten
│       ├── infoflora/pages/      # ~10.250 HTML-Seiten
│       └── iflora/pages/         # ~2.935 HTML-Seiten
└── README.md
```

## Quellen

| Quelle | Beschreibung |
|--------|-------------|
| Flora-Austriaca.at | Artendatenbank mit >9.000 Arten Europas |
| Niklfeld (1999) | Rote Liste gefährdeter Farn- und Blütenpflanzen Österreichs |
| Karrer (2024) | Ökologische Zeigerwerte der Gefäßpflanzen Österreichs. Stapfia 117 |
| Landolt et al. (2010) | Flora indicativa. Ökologische Zeigerwerte und biologische Kennzeichen |
| Ellenberg (1992) | Zeigerwerte von Pflanzen in Mitteleuropa. Scripta Geobotanica 18 |
| Mucina/Grabherr (1993) | Die Pflanzengesellschaften Österreichs, Teile I–III |
| Schratt-Ehrendorfer et al. (2022) | Rote Liste der Farn- und Blütenpflanzen Österreichs. Stapfia 114 |
| FFH-Richtlinie 92/43/EWG | Fauna-Flora-Habitat-Richtlinie der EU |
| Berner Konvention | Übereinkommen über die Erhaltung europäischer wildlebender Pflanzen und Tiere |
| CITES | Washingtoner Artenschutzübereinkommen |
| Info Flora | Schweizer Pflanzeninformationsplattform |
| i-flora.com | Online-Pflanzensteckbriefe |

## Tastaturkürzel

| Kürzel | Aktion |
|--------|--------|
| `Enter` (in Suche) | Bei genau 1 Ergebnis: direkt zur Auswahl hinzufügen |
| `Strg+Shift+C` | Tabelle als HTML kopieren |

## Online-Datenimport
`import_online_data.py` importiert Rote Listen (Tirol 2023, Vorarlberg 2016), FFH-Anhänge (UBA 2025), die Landes-Schutzverordnungen (Tirol, Vorarlberg, Salzburg, Kärnten) und die Biotoptypen-Steckbriefe Salzburg (charakteristische Pflanzenarten je Biotoptyp) mit Quellenangaben in den gemeinsamen Zustand.
