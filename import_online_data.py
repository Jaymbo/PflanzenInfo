#!/usr/bin/env python3
"""Importiert online verfügbare Artenlisten in den gemeinsamen PflanzenInfo-Zustand.

Quellen (Dateien in data/imports/, werden bei Bedarf heruntergeladen):
  - Rote Liste Tirol 2023 (Excel, Land Tirol)
  - Rote Liste Vorarlberg 2016 (PDF, Vorarlberger Naturschutzrat)
  - FFH-Richtlinie Anhänge II/IV/V – Gefäßpflanzen in Österreich (UBA, Stand 2025)
  - Tiroler Naturschutzverordnung 2006 (RIS, Anlagen 1–3)
  - Naturschutzverordnung Vorarlberg § 3 (RIS)
  - Salzburger Pflanzen- und Tierarten-Schutzverordnung 2017, Anlage 1 (RIS PDF)
  - Kärntner Pflanzenartenschutzverordnung, Anlagen I–III (RIS)
  - Biotoptypen-Steckbriefe Biotopkartierung Salzburg 2022 (charakteristische Pflanzenarten)

Aufruf:
    python3 import_online_data.py            # importiert alles
    python3 import_online_data.py --dry-run  # nur parsen/Statistik
"""
from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pymupdf
import openpyxl

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import pflanzen_mcp as pm  # noqa: E402

IMPORTS = ROOT / "data" / "imports"

URLS = {
    "tirol_rl_xlsx": "https://www.tirol.gv.at/fileadmin/themen/umwelt/naturschutz/downloads/Rote-Liste-und-Checkliste_Farn-und-Bluetenpflanzen-Tirols_2023.xlsx",
    "vbg_rl_pdf": "https://naturschutzrat.at/fileadmin/www.naturschutzrat.at/Studien/rotelisten_pflanzen-2016.pdf",
    "ffh_pdf": "https://umweltbundesamt.at/fileadmin/site/themen/naturschutz/pdf/arten_ffh_ii_iv_v_stand_2025.pdf",
    "tirol_nschvo": "https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=LrT&Gesetzesnummer=10000256",
    "vbg_nschvo": "https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=LrVbg&Gesetzesnummer=20000467",
    "sbg_anlage1": "https://ris.bka.gv.at/Dokumente/Landesnormen/LSB40020115/Anlage_1.pdf",
    "ktn_schutzvo": "https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=LrK&Gesetzesnummer=20000276",
    "sbg_biotope": "https://www.salzburg.gv.at/naturschutz-beitraege_44-22_biotopkartierung-salzburg-biotoptypen-steckbriefe.pdf",
}

FILES = {
    "tirol_rl_xlsx": "Rote-Liste-und-Checkliste_Farn-und-Bluetenpflanzen-Tirols_2023.xlsx",
    "vbg_rl_pdf": "rotelisten_pflanzen-2016.pdf",
    "ffh_pdf": "arten_ffh_ii_iv_v_stand_2025.pdf",
    "tirol_nschvo": "tirol_nschvo.html",
    "vbg_nschvo": "vbg_nschvo.html",
    "sbg_anlage1": "sbg_anlage1.pdf",
    "ktn_schutzvo": "ktn_schutzvo.html",
    "sbg_biotope": "sbg_biotoptypen_steckbriefe.pdf",
}


def ensure_file(key: str) -> Path:
    path = IMPORTS / FILES[key]
    if not path.is_file():
        IMPORTS.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(URLS[key], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            path.write_bytes(resp.read())
    return path


def html_lines(path: Path) -> List[str]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", raw, flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "\n", raw))
    return [l.strip() for l in text.split("\n") if l.strip()]


class Matcher:
    def __init__(self, db: pm.PlantDatabase) -> None:
        self.db = db
        self.by_sci: Dict[str, List[Dict[str, Any]]] = {}
        self.by_genus: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self.by_family: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for p in db.plants:
            sci = pm.normalize_text(p.get("scientificName"))
            if sci:
                self.by_sci.setdefault(sci, []).append(p)
            g = pm.normalize_text(p.get("genus"))
            if g:
                self.by_genus[g].append(p)
            f = pm.normalize_text(p.get("family"))
            if f:
                self.by_family[f].append(p)

    def match(self, raw: str) -> Optional[Dict[str, Any]]:
        raw = str(raw or "").strip()
        if not raw:
            return None
        n = pm.normalize_text(raw)
        hits = self.by_sci.get(n)
        if hits:
            return self.db.pick_representative(hits)
        res = self.db.resolve_name(raw)
        if res.get("status") == "matched":
            return self.db.find_by_identifier(str(res.get("edvCode") or "")) \
                or self.db.find_by_identifier(str(res.get("code") or ""))
        if res.get("status") == "ambiguous":
            for c in res.get("candidates") or []:
                p = self.db.find_by_identifier(str(c.get("edvCode") or "")) \
                    or self.db.find_by_identifier(str(c.get("code") or ""))
                if p:
                    return p
        return None

    def genus(self, name: str) -> List[Dict[str, Any]]:
        return list(self.by_genus.get(pm.normalize_text(name), []))

    def family(self, name: str) -> List[Dict[str, Any]]:
        return list(self.by_family.get(pm.normalize_text(name), []))


def plant_id(p: Dict[str, Any]) -> str:
    return str(p.get("edvCode") or p.get("code") or "")


def add_value(store: Dict[str, Dict[str, Any]], plant: Optional[Dict[str, Any]],
              value: str, source: str, url: str, page: Any = None,
              evidence: str = "source") -> None:
    if not plant:
        return
    pid = plant_id(plant)
    if not pid:
        return
    entry: Dict[str, Any] = {
        "value": value, "source": source, "url": url, "evidence": evidence,
    }
    if page not in (None, ""):
        entry["page"] = page
    store[pid] = entry


# ---------- Tirol Rote Liste (Excel) ----------

def parse_tirol_rl(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, int]]:
    path = ensure_file("tirol_rl_xlsx")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["Rote Liste & Checkliste"]
    nord: Dict[str, Any] = {}
    ost: Dict[str, Any] = {}
    stats = {"rows": 0, "matched": 0, "unmatched": 0, "nord": 0, "ost": 0}
    for row in ws.iter_rows(min_row=3, values_only=True):
        taxon = row[1] if len(row) > 1 else None
        if not taxon:
            continue
        stats["rows"] += 1
        plant = m.match(str(taxon))
        if not plant:
            stats["unmatched"] += 1
            continue
        stats["matched"] += 1
        rl_n = row[5] if len(row) > 5 else None
        rl_o = row[9] if len(row) > 9 else None
        if rl_n not in (None, ""):
            add_value(nord, plant, str(rl_n).strip(), "rlTirol2023", URLS["tirol_rl_xlsx"])
            stats["nord"] += 1
        if rl_o not in (None, ""):
            add_value(ost, plant, str(rl_o).strip(), "rlTirol2023", URLS["tirol_rl_xlsx"])
            stats["ost"] += 1
    return nord, ost, stats


# ---------- Vorarlberg Rote Liste (PDF) ----------

LAT_RE = re.compile(
    r"^[A-Z][a-z]+(?:\s+(?:x|×)\s+[a-z][a-z-]+|\s+[a-z][a-z-]+)+"
    r"(?:\s+(?:subsp\.|var\.|agg\.|s\.\s*str\.|s\.\s*lat\.|f\.)\s*[a-z][a-z-]+)?"
    r"(?:\s+[A-Z][a-z]+)?$"
)
RL_CODES = {"LC", "NT", "VU", "EN", "CR", "RE", "R", "-", "?", "DD", "EX", "EW", "0", "1", "2", "3", "4", "*", "ne"}


def parse_vbg_rl(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, int]]:
    doc = pymupdf.open(ensure_file("vbg_rl_pdf"))
    values: Dict[str, Any] = {}
    stats = {"rows": 0, "matched": 0, "unmatched": 0}
    for pno in range(15, min(70, len(doc))):
        lines = [l.strip() for l in doc[pno].get_text().split("\n")]
        lines = [l for l in lines if l]
        i = 0
        while i < len(lines):
            line = lines[i]
            if LAT_RE.match(line) and i + 2 < len(lines):
                ger = lines[i + 1]
                if ger in ("Wissenschaftlicher Name", "Deutscher Name") or ger in RL_CODES:
                    i += 1
                    continue
                code = None
                for j in range(i + 2, min(i + 5, len(lines))):
                    if lines[j] in RL_CODES:
                        code = lines[j]
                        break
                if code:
                    stats["rows"] += 1
                    plant = m.match(line)
                    if plant:
                        stats["matched"] += 1
                        add_value(values, plant, code, "rlVorarlberg2016", URLS["vbg_rl_pdf"], pno + 1)
                    else:
                        stats["unmatched"] += 1
                    i += 3
                    continue
            i += 1
    return values, stats


# ---------- FFH-Richtlinie (UBA PDF) ----------

def parse_ffh(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, int]]:
    doc = pymupdf.open(ensure_file("ffh_pdf"))
    lines: List[Tuple[int, str]] = []
    for pno in range(len(doc)):
        for l in doc[pno].get_text().split("\n"):
            l = l.strip()
            if l:
                lines.append((pno + 1, l))
    values: Dict[str, Any] = {}
    stats = {"rows": 0, "matched": 0, "unmatched": 0, "expanded": 0}
    start = next((i for i, (_p, l) in enumerate(lines) if l == "Gefäßpflanzen"), None)
    end = next((i for i, (_p, l) in enumerate(lines) if l == "Moose und Flechten"), len(lines))
    if start is None:
        return values, stats
    i = start + 2  # skip "Gefäßpflanzen" + "Anhang"
    while i + 2 < end:
        latin, ger, anhang = lines[i][1], lines[i + 1][1], lines[i + 2][1]
        if not re.match(r"^[A-Z][a-z]+", latin) or not re.match(r"^(II|IV|V)\b", anhang):
            i += 1
            continue
        page = lines[i][0]
        stats["rows"] += 1
        latin_clean = re.sub(r"\s*\(\*\)", "", latin).strip()
        if latin_clean.endswith(" spp."):
            genus = latin_clean[:-5].strip()
            plants = m.genus(genus)
            for p in plants:
                add_value(values, p, "Anhang " + anhang, "ffhRichtlinie", URLS["ffh_pdf"], page)
                stats["expanded"] += 1
            if plants:
                stats["matched"] += 1
            else:
                stats["unmatched"] += 1
        else:
            plant = m.match(latin_clean)
            if plant:
                stats["matched"] += 1
                add_value(values, plant, "Anhang " + anhang, "ffhRichtlinie", URLS["ffh_pdf"], page)
            else:
                stats["unmatched"] += 1
        i += 3
    return values, stats


# ---------- Schutzverordnungen ----------

def extract_latin_entries(text: str) -> List[Tuple[str, Optional[str]]]:
    """Extrahiert lateinische Namen aus Text wie 'A – B spp., C d L.'.

    Rückgabe: Liste (name, genus_or_none). 'spp.' wird als (genus, 'spp') markiert.
    """
    out: List[Tuple[str, Optional[str]]] = []
    text = re.sub(r"^.*?[–—]\s*", "", text)  # nur nach Gedankenstrich
    # Ausnahmen wie "mit Ausnahme ... – Bromus erectus" merken
    exceptions: List[str] = []
    exc_match = re.search(r"mit Ausnahme.*?[–—]\s*(.+)$", text)
    if exc_match:
        exceptions = re.findall(r"([A-Z][a-z]+ [a-z][a-z-]+)", exc_match.group(1))
        text = text[:exc_match.start()]
    parts = re.split(r",|\s+und\s+", text)
    for part in parts:
        part = part.strip()
        if not part:
            continue
        m_spp = re.match(r"^([A-Z][a-z]+)\s+spp\.", part)
        if m_spp:
            out.append((m_spp.group(1), "spp"))
            continue
        m_name = re.match(r"^([A-Z][a-z]+(?:\s+[a-z][a-z-]+)?(?:\s+subsp\.\s+[a-z][a-z-]+)?)", part)
        if m_name:
            name = m_name.group(1)
            if name in exceptions:
                continue
            out.append((name, None))
    return out


def resolve_entries(m: Matcher, entries: Iterable[Tuple[str, Optional[str]]]) -> List[Dict[str, Any]]:
    plants: List[Dict[str, Any]] = []
    for name, kind in entries:
        if kind == "spp":
            plants.extend(m.genus(name))
        else:
            p = m.match(name)
            if p:
                plants.append(p)
    return plants


def parse_tirol_nschvo(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, int]]:
    lines = html_lines(ensure_file("tirol_nschvo"))
    values: Dict[str, Any] = {}
    stats = {"matched": 0, "unmatched": 0}
    sections = [
        ("Anlage 1", "Anl. 2", "streng geschützt (Anlage 1)", 1),
        ("Anlage 2", "Anlage 3", "gänzlich geschützt (Anlage 2)", 2),
        ("Anlage 3", "Anl. 4", "teilweise geschützt (Anlage 3)", 3),
    ]
    priority = {"streng geschützt (Anlage 1)": 3, "gänzlich geschützt (Anlage 2)": 2, "teilweise geschützt (Anlage 3)": 1}
    for start_marker, end_marker, value, _n in sections:
        try:
            start = lines.index(start_marker)
        except ValueError:
            continue
        end = next((i for i in range(start + 1, len(lines)) if lines[i] == end_marker), len(lines))
        for line in lines[start + 1:end]:
            if "–" in line or "—" in line:
                entries = extract_latin_entries(line)
                plants = resolve_entries(m, entries)
                if plants:
                    stats["matched"] += len(plants)
                elif re.search(r"[A-Z][a-z]+", line.split("–")[-1]):
                    stats["unmatched"] += 1
                for p in plants:
                    pid = plant_id(p)
                    if pid not in values or priority[value] > priority[values[pid]["value"]]:
                        add_value(values, p, value, "nschvoTirol", URLS["tirol_nschvo"])
            elif "(" in line and not line.startswith(("Anlage", "Anl.", "Text", "§")):
                # Anlage 1: "Botrychium simplex Hitchc. (Einfacher Traubenfarn)"
                before = line.split(" (", 1)[0]
                m_name = re.match(r"^([A-Z][a-z]+ [a-z][a-z-]+(?:\s+subsp\.\s+[a-z][a-z-]+)?)", before)
                if m_name:
                    p = m.match(m_name.group(1))
                    if p:
                        stats["matched"] += 1
                        add_value(values, p, value, "nschvoTirol", URLS["tirol_nschvo"])
                    else:
                        stats["unmatched"] += 1
    return values, stats


def parse_vbg_nschvo(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, int]]:
    lines = html_lines(ensure_file("vbg_nschvo"))
    values: Dict[str, Any] = {}
    stats = {"matched": 0, "unmatched": 0, "expanded": 0}
    try:
        start = lines.index("§ 3*)" )
    except ValueError:
        start = next(i for i, l in enumerate(lines) if l.startswith("Vollkommen geschützte Pflanzen"))
    end = None
    for i in range(start, len(lines)):
        if lines[i].startswith("*) Fassung"):
            end = i
            break
    end = end or len(lines)
    for line in lines[start:end]:
        if "(" not in line or ")" not in line:
            continue
        if not re.match(r"^[A-ZÄÖÜ][^()]+\([^)]*\)", line):
            continue
        inside = line[line.rfind("(") + 1:line.rfind(")")].strip()
        if not inside:
            continue
        if "alle Arten" in line or "spec." in inside or "spp." in inside or re.match(r"^[A-Z][a-z]+$", inside):
            if re.match(r"^[A-Z][a-z]+$", inside):
                # Gattung oder Familie
                if inside.endswith("aceae"):
                    plants = m.family(inside)
                else:
                    plants = m.genus(inside)
                if plants:
                    stats["matched"] += 1
                    stats["expanded"] += len(plants)
                for p in plants:
                    add_value(values, p, "vollkommen geschützt (§ 3)", "nschvoVorarlberg", URLS["vbg_nschvo"])
            else:
                # "Muscari spec." o.ä.
                genus = inside.split()[0]
                plants = m.genus(genus)
                if plants:
                    stats["matched"] += 1
                    stats["expanded"] += len(plants)
                for p in plants:
                    add_value(values, p, "vollkommen geschützt (§ 3)", "nschvoVorarlberg", URLS["vbg_nschvo"])
            continue
        # ggf. mehrere Namen in Klammern, z.B. "A, B"
        names = [x.strip() for x in inside.split(",") if x.strip()]
        for name in names:
            p = m.match(name)
            if p:
                stats["matched"] += 1
                add_value(values, p, "vollkommen geschützt (§ 3)", "nschvoVorarlberg", URLS["vbg_nschvo"])
            else:
                stats["unmatched"] += 1
    return values, stats


def parse_sbg_schutzvo(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, int]]:
    doc = pymupdf.open(ensure_file("sbg_anlage1"))
    values: Dict[str, Any] = {}
    stats = {"rows": 0, "matched": 0, "unmatched": 0, "expanded": 0}
    cols = ["A", "B", "C", "D"]
    for pno in range(len(doc)):
        tabs = doc[pno].find_tables()
        for table in tabs.tables:
            for row in table.extract():
                if not row or not row[0]:
                    continue
                name_cell = str(row[0]).replace("\n", " ").strip()
                if not name_cell or name_cell.startswith(("Pflanzenart", "Schutzkategorie")):
                    continue
                marks = [cols[i] for i in range(4) if i + 1 < len(row) and str(row[i + 1] or "").strip().upper() == "X"]
                if not marks:
                    continue
                stats["rows"] += 1
                inside = name_cell[name_cell.rfind("(") + 1:name_cell.rfind(")")].strip() if "(" in name_cell else ""
                if not inside:
                    continue
                # Synonyme nach "fr." oder Komma: ersten Namen verwenden
                inside = re.split(r",\s*(?:fr\.|syn\.)", inside)[0].strip()
                names = [x.strip() for x in inside.split(",") if x.strip()]
                plants: List[Dict[str, Any]] = []
                for name in names:
                    if re.search(r"\b(?:sp\.|spp\.|spec\.)\b", name):
                        genus = name.split()[0]
                        plants.extend(m.genus(genus))
                    else:
                        p = m.match(name)
                        if p:
                            plants.append(p)
                if not plants:
                    stats["unmatched"] += 1
                    continue
                stats["matched"] += 1
                if len(plants) > 1:
                    stats["expanded"] += len(plants) - 1
                if "D" in marks and not any(x in marks for x in ("A", "B", "C")):
                    value = "teilweise geschützt (Spalte D)"
                elif "C" in marks:
                    value = "vollkommen geschützt (Spalte C, nur Salzburg-Umgebung/Stadt Salzburg)"
                elif "B" in marks:
                    value = "vollkommen geschützt (Spalte B)"
                else:
                    value = "vollkommen geschützt (Spalte A)"
                for p in plants:
                    add_value(values, p, value, "pflSchutzSalzburg", URLS["sbg_anlage1"], pno + 1)
    return values, stats


def parse_ktn_schutzvo(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, int]]:
    lines = html_lines(ensure_file("ktn_schutzvo"))
    values: Dict[str, Any] = {}
    stats = {"matched": 0, "unmatched": 0}
    sections = [
        ("Anlage I:", "Anlage II", "vollkommen geschützt (Anlage I)"),
        ("Anlage II", "Anlage III", "vollkommen geschützt, nicht heimisch (Anlage II)"),
        ("Anlage III", None, "teilweise geschützt (Anlage III)"),
    ]
    for start_marker, end_marker, value in sections:
        try:
            start = lines.index(start_marker)
        except ValueError:
            continue
        end = next((i for i in range(start + 1, len(lines)) if end_marker and lines[i] == end_marker), len(lines))
        for i in range(start + 1, end - 1):
            line = lines[i]
            if not LAT_RE.match(line):
                continue
            if lines[i + 1] in ("Wissenschaftlicher Name", "Deutscher Name"):
                continue
            p = m.match(line)
            if p:
                stats["matched"] += 1
                add_value(values, p, value, "pflSchutzKaernten", URLS["ktn_schutzvo"])
            else:
                stats["unmatched"] += 1
    return values, stats


# ---------- Biotoptypen Salzburg -> Pflanzen ----------

def parse_sbg_biotopes(m: Matcher) -> Tuple[Dict[str, Any], Dict[str, int]]:
    doc = pymupdf.open(ensure_file("sbg_biotope"))
    plant_biotopes: Dict[str, set] = defaultdict(set)
    plant_first_page: Dict[str, int] = {}
    plant_obj: Dict[str, Dict[str, Any]] = {}
    stats = {"profiles": 0, "species_lines": 0, "matched": 0, "unmatched": 0}
    title_re = re.compile(r"^\d+(?:\.\d+)+\s+BT\s+(.+)$")
    current_title: Optional[str] = None
    in_species = False
    heading_re = re.compile(r"^[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\- ,/()]{2,80}:$")

    for pno in range(len(doc)):
        lines = [l.strip() for l in doc[pno].get_text().split("\n") if l.strip()]
        for line in lines:
            mt = title_re.match(line)
            if mt:
                current_title = f"{line.split(' BT ')[0]} {mt.group(1).strip()}"
                stats["profiles"] += 1
                in_species = False
                continue
            if line.startswith("Charakteristische Pflanzenarten"):
                in_species = True
                continue
            if in_species:
                if heading_re.match(line) or title_re.match(line) or line.startswith(("Gefährdungsfaktoren", "Pflanzensoziologische", "Bezug zu FFH", "Kartierungshinweise", "Schutz nach", "Gefährdung nach", "Beschreibung des", "Charakterisierung des")):
                    in_species = False
                    continue
                if "(" not in line or ")" not in line:
                    continue
                stats["species_lines"] += 1
                inside = line[line.rfind("(") + 1:line.rfind(")")].strip()
                if not inside:
                    continue
                last_genus = None
                for part in [x.strip() for x in inside.split(",") if x.strip()]:
                    mm = re.match(r"^([A-Z])\.\s*([a-z][a-z-]+)", part)
                    if mm and last_genus:
                        name = f"{last_genus} {mm.group(2)}"
                    else:
                        mn = re.match(r"^([A-Z][a-z]+)\s+([a-z][a-z-]+)", part)
                        if not mn:
                            continue
                        last_genus = mn.group(1)
                        name = f"{mn.group(1)} {mn.group(2)}"
                    p = m.match(name)
                    if p:
                        stats["matched"] += 1
                        pid = plant_id(p)
                        plant_obj[pid] = p
                        if current_title:
                            plant_biotopes[pid].add(current_title)
                        plant_first_page.setdefault(pid, pno + 1)
                    else:
                        stats["unmatched"] += 1
    values: Dict[str, Any] = {}
    for pid, bios in plant_biotopes.items():
        p = plant_obj[pid]
        val = "; ".join(sorted(bios))
        add_value(values, p, val[:4000], "biotopSalzburg", URLS["sbg_biotope"], plant_first_page.get(pid))
    return values, stats


# ---------- Anwenden ----------

def apply_values(svc: pm.PflanzenService, category: str, values: Dict[str, Any], dry: bool) -> int:
    if dry or not values:
        return 0
    items = []
    for pid, meta in values.items():
        entry = {"identifier": pid, "value": meta["value"]}
        for f in ("source", "url", "page", "evidence", "note", "citation"):
            if meta.get(f) not in (None, ""):
                entry[f] = meta[f]
        items.append(entry)
    total = 0
    for i in range(0, len(items), 4000):
        chunk = items[i:i + 4000]
        res = svc.tool_set_values({"category": category, "values": chunk})
        total += res.get("set", len(chunk))
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    dry = args.dry_run

    svc = pm.PflanzenService(
        ROOT / "data" / "flora_austriaca_full.json",
        ROOT / "data" / "ki_liste.json",
        ROOT / "data" / "shared_state.json",
        ROOT / "data" / "problems.json",
    )
    db = svc.db
    m = Matcher(db)

    # Kategorien/Sources aktualisieren
    cats = [
        dict(label="FFH-Richtlinie", key="ffhArt", group="Schutz & Gefährdung", folder="core", source="ffhRichtlinie", defaultOn=True,
             description="FFH-Art nach FFH-Richtlinie (Anhänge II/IV/V, Gefäßpflanzen in Österreich, UBA Stand 2025).",
             missing_policy="custom", missing_label="–", missing_note="Keine FFH-Art (nicht im FFH-Dokument enthalten)",
             source_info=dict(name="FFH-Richtlinie 92/43/EWG – Arten der Anhänge II, IV und V in Österreich (UBA, Stand 2025)",
                              url=URLS["ffh_pdf"], citation="Umweltbundesamt (2025): Arten der Anhänge II, IV und V der FFH-Richtlinie in Österreich, Stand Dezember 2025.",
                              description="Gefäßpflanzen, Moose, Flechten und Tiere; für Pflanzen wurden die Gefäßpflanzen übernommen.")),
        dict(label="Schutz nach Tiroler Naturschutzverordnung (Stand 2026)", key="schutzTirol", group="Schutz & Gefährdung", folder="core", source="nschvoTirol",
             description="Schutz nach Tiroler Naturschutzverordnung 2006 (Anlagen 1–3).",
             missing_policy="custom", missing_label="–", missing_note="Nicht geschützt nach Tiroler Naturschutzverordnung (nicht im Dokument enthalten)",
             source_info=dict(name="Tiroler Naturschutzverordnung 2006", url=URLS["tirol_nschvo"],
                              citation="Verordnung der Tiroler Landesregierung vom 18. April 2006 über geschützte Pflanzenarten, geschützte Tierarten und geschützte Vogelarten (LGBl. Nr. 39/2006), Fassung vom 22.12.2026",
                              description="Anlage 1: streng geschützte FFH-Pflanzenarten; Anlage 2: gänzlich geschützte Pflanzenarten; Anlage 3: teilweise geschützte Pflanzenarten.")),
        dict(label="Rote Liste Tirol (Nordtirol)", key="roteListeTirolNord", group="Schutz & Gefährdung", folder="core", source="rlTirol2023",
             description="Rote Liste der Farn- und Blütenpflanzen Tirols – Nordtirol (Pagitz et al. 2023).",
             missing_policy="custom", missing_label="–", missing_note="Kein Vorkommen in Nordtirol laut Roter Liste Tirol (nicht im Dokument enthalten)",
             source_info=dict(name="Rote Liste und Checkliste der Farn- und Blütenpflanzen Nord- und Osttirols (2023)",
                              url=URLS["tirol_rl_xlsx"],
                              citation="Pagitz, K., Stöhr, O., Thalinger, M. et al. (2023): Rote Liste und Checkliste der Farn- und Blütenpflanzen Nord- und Osttirols. Natur in Tirol 16: 1–295.",
                              description="Excel-Tabelle des Landes Tirol (Spalten Nordtirol/Osttirol RL).")),
        dict(label="Rote Liste Tirol (Osttirol)", key="roteListeTirolOst", group="Schutz & Gefährdung", folder="core", source="rlTirol2023",
             description="Rote Liste der Farn- und Blütenpflanzen Tirols – Osttirol (Pagitz et al. 2023).",
             missing_policy="custom", missing_label="–", missing_note="Kein Vorkommen in Osttirol laut Roter Liste Tirol (nicht im Dokument enthalten)"),
        dict(label="Rote Liste der Farn- und Blütenpflanzen Vorarlbergs", key="roteListeVbg2016", group="Schutz & Gefährdung", folder="core", source="rlVorarlberg2016",
             description="Aktualisierte Rote Liste der Farn- und Blütenpflanzen Vorarlbergs (Amann 2016).",
             missing_policy="unknown", missing_label="?", missing_note="Nicht im Dokument vorhanden",
             source_info=dict(name="Aktualisierte Rote Liste der Farn- und Blütenpflanzen Vorarlbergs (Amann 2016)",
                              url=URLS["vbg_rl_pdf"],
                              citation="Amann, G. (2016): Aktualisierte Rote Liste der Farn- und Blütenpflanzen Vorarlbergs. 161 S. Online-Beilage zu: Grabherr et al., Das Pflanzenleben Vorarlbergs.",
                              description="Rote Liste Vorarlberg 2016 (Spalte RL VLBG 2016 END).")),
        dict(label="Schutz nach NSchVO Vorarlberg (Stand 2026)", key="schutzVorarlberg", group="Schutz & Gefährdung", folder="core", source="nschvoVorarlberg",
             description="Schutz nach Naturschutzverordnung Vorarlberg § 3 (vollkommen geschützte Pflanzen).",
             missing_policy="custom", missing_label="–", missing_note="Nicht gesondert geschützt nach NSchVO Vorarlberg (nicht im Dokument enthalten)",
             source_info=dict(name="Naturschutzverordnung Vorarlberg", url=URLS["vbg_nschvo"],
                              citation="Verordnung der Vorarlberger Landesregierung über den Schutz der Pflanzen- und Tierarten (Naturschutzverordnung), § 3, Fassung vom 22.12.2026",
                              description="§ 3 vollkommen geschützte Pflanzen (inkl. gattungsweiser Schutz).")),
        dict(label="Salzburger Pflanzen- und Tierartenschutzverordnung (Stand 2026)", key="schutzSalzburg", group="Schutz & Gefährdung", folder="core", source="pflSchutzSalzburg",
             description="Schutz nach Salzburger Pflanzen- und Tierarten-Schutzverordnung 2017, Anlage 1.",
             missing_policy="custom", missing_label="–", missing_note="Nicht geschützt nach Salzburger Pflanzen- und Tierarten-Schutzverordnung (nicht im Dokument enthalten)",
             source_info=dict(name="Pflanzen- und Tierarten-Schutzverordnung 2017 (Salzburg)", url=URLS["sbg_anlage1"],
                              citation="Verordnung der Salzburger Landesregierung vom 12. Oktober 2017 über den besonderen Schutz bestimmter Pflanzen- und Tierarten (Pflanzen- und Tierarten-Schutzverordnung 2017), Anlage 1, LGBl Nr 93/2017",
                              description="Anlage 1: geschützte Pflanzenarten (Spalten A–D).")),
        dict(label="Kärntner Pflanzenartenschutzverordnung (Stand 2026)", key="schutzKaernten", group="Schutz & Gefährdung", folder="core", source="pflSchutzKaernten",
             description="Schutz nach Kärntner Pflanzenartenschutzverordnung (Anlagen I–III).",
             missing_policy="custom", missing_label="–", missing_note="Nicht geschützt nach Kärntner Pflanzenartenschutzverordnung (nicht im Dokument enthalten)",
             source_info=dict(name="Pflanzenartenschutzverordnung Kärnten", url=URLS["ktn_schutzvo"],
                              citation="Verordnung der Kärntner Landesregierung vom 30. Jänner 2007 über den Schutz wildwachsender Pflanzen (Pflanzenartenschutzverordnung), Anlagen I–III, Fassung vom 22.12.2026",
                              description="Anlage I: vollkommen geschützte heimische Pflanzen; Anlage II: vollkommen geschützte nicht heimische Pflanzen; Anlage III: teilweise geschützte Pflanzen.")),
        dict(label="Biotoptypen (Salzburg)", key="biotoptypSalzburg", group="Weitere Infos – Biotope", folder="more", source="biotopSalzburg", defaultOn=False,
             description="Biotoptypen, für die die Art in den Biotoptypen-Steckbriefen der Biotopkartierung Salzburg als charakteristische Pflanzenart genannt ist.",
             missing_policy="unknown", missing_label="?", missing_note="Keine Angabe in den Biotoptypen-Steckbriefen Salzburg",
             source_info=dict(name="Biotopkartierung Salzburg – Revision: Biotoptypen-Steckbriefe (2022)",
                              url=URLS["sbg_biotope"],
                              citation="Nowotny, G., Pflugbeil, G., Brunner, E., Stöhr, O. & Wittmann, H. (2022): Biotopkartierung Salzburg – Revision. Biotoptypen-Steckbriefe. Naturschutz-Beiträge 44/22, Land Salzburg.",
                              description="Charakteristische Pflanzenarten je Biotoptyp (Salzburg).")),
    ]
    for c in cats:
        if not dry:
            svc.tool_add_category({**c, "update_existing": True})

    tasks = [
        ("roteListeTirolNord", parse_tirol_rl),
        ("roteListeTirolOst", None),
        ("roteListeVbg2016", parse_vbg_rl),
        ("ffhArt", parse_ffh),
        ("schutzTirol", parse_tirol_nschvo),
        ("schutzVorarlberg", parse_vbg_nschvo),
        ("schutzSalzburg", parse_sbg_schutzvo),
        ("schutzKaernten", parse_ktn_schutzvo),
        ("biotoptypSalzburg", parse_sbg_biotopes),
    ]

    tirol_nord = tirol_ost = None
    for category, parser in tasks:
        if category == "roteListeTirolOst":
            values, stats = tirol_ost, {}
        elif category == "roteListeTirolNord":
            tirol_nord, tirol_ost, stats = parse_tirol_rl(m)
            values = tirol_nord
        else:
            values, stats = parser(m)
        written = apply_values(svc, category, values, dry)
        print(f"{category}: {len(values)} Werte" + (f", geschrieben {written}" if not dry else "") + f" | {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
