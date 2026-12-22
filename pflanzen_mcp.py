#!/usr/bin/env python3
"""
PflanzenInfo MCP-Server
=======================

Model-Context-Protocol-Server, mit dem eine KI (z.B. ChatGPT, Claude oder
Claude Desktop) Pflanzen aus handschriftlichen Notizen in die PflanzenInfo-
KI-Liste (`data/ki_liste.json`) eintragen kann.

Die App holt sich diese Liste über den Button "🤖 KI-Liste laden".

Verwendet nur die Python-Standardbibliothek (keine Installation nötig).

Transporte:
    1) stdio (Standard) – für lokale MCP-Clients (Claude Desktop,
       ChatGPT-Desktop-App, Codex, Continue, eigene Clients):
           python pflanzen_mcp.py
    2) Streamable HTTP – für Remote-Clients wie ChatGPT im Browser
       (direkt über öffentliche HTTPS-URL oder über OpenAI Secure MCP Tunnel):
           python pflanzen_mcp.py --http
           python pflanzen_mcp.py --http --host 0.0.0.0 --port 8766

Optionale Argumente (v.a. für Tests):
    --data-file <pfad>   Pflanzen-Datenbank (Standard: data/flora_austriaca_full.json)
    --list-file <pfad>   Standardliste 'ki' als Spiegel (Standard: data/ki_liste.json,
                         oder Umgebungsvariable PFLANZEN_LIST_FILE)
    --state-file <pfad>  Gemeinsamer Zustand: zusätzliche Pflanzen, Kategorien,
                         Werte und Listen (Standard: data/shared_state.json,
                         oder Umgebungsvariable PFLANZEN_STATE_FILE)
    --static-dir <pfad>  Ordner der Web-App für den HTTP-Modus (Standard: Projektordner)
    --no-static          Keine Web-App über den HTTP-Server ausliefern
    --http               Streamable-HTTP-Transport statt stdio
    --host / --port      Adresse des HTTP-Servers (Standard: 127.0.0.1:8766)
    --path               MCP-Endpunkt (Standard: /mcp)
    --auth-token         Optionaler Bearer-Token (besser: Umgebungsvariable
                         PFLANZEN_AUTH_TOKEN)
    --allow-origin       Zusätzlich erlaubte Origin-Header (mehrfach angebbar)
    --tls-cert/--tls-key HTTPS direkt im Server (sonst Reverse Proxy davor)
"""
from __future__ import annotations

import argparse
import copy
import difflib
import gzip
import hmac
import io
import json
import os
import re
import ssl
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

try:  # Datei-Lock zwischen mehreren Prozessen (Linux/macOS); Windows: nur Thread-Lock
    import fcntl  # type: ignore
except ImportError:  # pragma: no cover
    fcntl = None

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_FILE = BASE_DIR / "data" / "flora_austriaca_full.json"
DEFAULT_LIST_FILE = BASE_DIR / "data" / "ki_liste.json"
DEFAULT_STATE_FILE = BASE_DIR / "data" / "shared_state.json"
DEFAULT_PROBLEMS_FILE = BASE_DIR / "data" / "problems.json"
# Unterstützte MCP-Protokollversionen (neueste zuerst). Die Tools dieses
# Servers nutzen nur Basisfunktionen, die in allen diesen Revisionen gleich
# funktionieren. Beim initialize wird die Version des Clients übernommen,
# wenn sie unterstützt wird (MCP-Versionsverhandlung).
SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
DEFAULT_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[0]
MAX_LIST_ENTRIES = 5000
MAX_NAME_LENGTH = 200
MAX_CANDIDATES = 5
MAX_PLANTS_PER_CALL = 500
MAX_VALUES_PER_CALL = 5000
DEFAULT_HTTP_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 8766
DEFAULT_HTTP_PATH = "/mcp"
MAX_HTTP_BODY_BYTES = 5_000_000
LOCAL_ORIGIN_HOSTS = ("localhost", "127.0.0.1", "::1")
DEFAULT_LIST_ID = "ki"
CATEGORY_KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,60}$")

SERVER_INSTRUCTIONS = (
    "PflanzenInfo: Gemeinsame Pflanzen-Datenbank und Listen (alle Aenderungen "
    "sind fuer alle Nutzer sichtbar). Werkzeuge: pflanzen_search/pflanzen_get "
    "zum Nachschlagen; pflanzen_add_names/pflanzen_add_codes/pflanzen_remove_codes/"
    "pflanzen_clear_list fuer Listen (Standardliste 'ki', optional list=<id>); "
    "pflanzen_list_create/pflanzen_list_list/pflanzen_list_delete fuer eigene "
    "Listen; pflanzen_add_plants fuer neue Pflanzen in der Datenbank; "
    "pflanzen_add_category + pflanzen_set_values, um neue Kategorien/Spalten "
    "(z.B. 'Rote Liste AT 2017' aus einem PDF) anzulegen und Werte fuer Pflanzen "
    "zu setzen (mit url/page fuer Quellenlink); pflanzen_get_values/"
    "pflanzen_get_missing_values/pflanzen_check_values/pflanzen_info zum Pruefen. "
    "Listen haben mode='manual' (nur eingetragene Pflanzen) oder 'all' (alle Pflanzen inkl. spaeter hinzugefuegter). Kategorien haben missing_policy ('unknown'/'not_endangered'/'custom'), das festlegt, was bei Pflanzen ohne Wert (auch neu hinzugefuegten) angezeigt wird. Wenn der Nutzer "
    "einen Fehler findet oder sich etwas wuenscht, das mit den vorhandenen "
    "Werkzeugen nicht umsetzbar ist (fehlende Funktion, Datenquelle, Darstellung, "
    "Export), melde es mit pflanzen_report_problem (kind='problem' bzw. "
    "'feature') und beschreibe es klar. Das Programm entwickelt sich durch diese "
    "Meldungen automatisch weiter. Workflow: Namen "
    "mit pflanzen_add_names uebergeben (clear_existing=true ersetzt die Liste); "
    "bei 'ambiguous' nachfragen und mit pflanzen_add_codes eindeutig eintragen; "
    "bei 'not_found' mit pflanzen_search suchen oder den Namen erfragen. Nicht "
    "raten. Neue Kategorien zuerst mit pflanzen_add_category anlegen, dann Werte "
    "mit pflanzen_set_values setzen (Schluessel: Code, EDV-Code oder "
    "wissenschaftlicher Name). "
    "Foto/Handschrift-Workflow: Kuerzel in vollstaendige wissenschaftliche Namen "
    "uebersetzen und mit pflanzen_add_entries in eine eigene Liste eintragen "
    "(inkl. biotoptyp pro Eintrag, z.B. 'Biotoptyp 1 Wald'); unklare Eintraege "
    "mit pflanzen_search klaeren. Mit pflanzen_profile_list/pflanzen_profile_save "
    "Spaltenprofile (z.B. Tirol, Vorarlberg) verwalten und mit "
    "pflanzen_export_excel eine Excel-Datei (ein Tabellenblatt pro Biotoptyp) "
    "erzeugen und den Download-Link nennen."
)


def negotiate_protocol_version(client_version: Any) -> str:
    """Wählt die Protokollversion für die Session (MCP-Versionsverhandlung)."""
    if isinstance(client_version, str) and client_version in SUPPORTED_PROTOCOL_VERSIONS:
        return client_version
    return DEFAULT_PROTOCOL_VERSION

# Felder, die pflanzen_get kompakt zurückgibt
DETAIL_FIELDS = [
    "code", "scientificName", "author", "family", "genus", "germanName",
    "synonyms", "edvCode", "roteListeAT2022", "roteListeAT", "roteListeCH",
    "schutzstatusCH", "ffhAnhang", "ffhAnhangLegal", "ffhPrioritaet",
    "ell_L", "ell_T", "ell_K", "ell_F",
    "ell_R", "ell_N", "ell_S", "landolt_num_F", "landolt_num_L",
    "landolt_num_R", "landolt_num_T", "landolt_num_N", "landolt_num_K",
    "landolt_num_S", "lebensform", "lebensraum", "bluetezeit", "status",
    "verbreitungAT",
]


def normalize_text(text: Any) -> str:
    """Kleinschreibung, Umlaute entfernen, Sonderzeichen zu Leerzeichen."""
    if text is None:
        return ""
    s = str(text).replace("ß", "ss").replace("ẞ", "SS").replace("×", " ")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def clean_name_input(raw: str) -> str:
    """Entfernt Nummerierung/Aufzählungszeichen und überflüssige Leerzeichen."""
    s = str(raw).strip()
    s = re.sub(r"^\s*(?:[-•*]|\d+[.)]?)\s*", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .,;:")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def validate_string_list(value: Any, field: str, max_items: int) -> List[str]:
    if not isinstance(value, list):
        raise ValueError(f"'{field}' muss eine Liste von Texten sein.")
    if len(value) > max_items:
        raise ValueError(f"Zu viele Einträge in '{field}' (max. {max_items}).")
    result: List[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"Alle Einträge in '{field}' müssen Texte sein.")
        if len(item) > MAX_NAME_LENGTH:
            raise ValueError(
                f"Eintrag in '{field}' ist zu lang (max. {MAX_NAME_LENGTH} Zeichen)."
            )
        cleaned = item.strip()
        if cleaned:
            result.append(cleaned)
    if not result:
        raise ValueError(f"'{field}' darf nicht leer sein.")
    return result


def plant_key(plant: Dict[str, Any]) -> str:
    """Eindeutiger Pflanzenschlüssel (wie plantMergeKey in js/app.js)."""
    edv = str(plant.get("edvCode") or "").strip()
    if edv:
        return "edv:" + edv
    return "code:" + str(plant.get("code") or "") + "|" + str(plant.get("scientificName") or "")


def slugify_key(text: str) -> str:
    """Erzeugt einen gültigen Kategorie-/Listen-Schlüssel aus einem Text."""
    s = normalize_text(text).replace(" ", "_")
    s = re.sub(r"_+", "_", s).strip("_")
    if not s or not s[0].isalpha():
        s = "kat_" + s
    return s[:60]


def parse_js_keys(filename: str, pattern: str) -> List[str]:
    """Liest Schlüssel aus einer JS-Datei (z.B. CATEGORIES/SOURCES)."""
    path = BASE_DIR / "js" / filename
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    return re.findall(pattern, text)


_BASE_CATEGORY_KEYS: Optional[set] = None
_BASE_SOURCE_KEYS: Optional[set] = None


def base_category_keys() -> set:
    global _BASE_CATEGORY_KEYS
    if _BASE_CATEGORY_KEYS is None:
        _BASE_CATEGORY_KEYS = set(parse_js_keys("categories.js", r'key:\s*"([^"]+)"'))
    return _BASE_CATEGORY_KEYS


def base_source_keys() -> set:
    global _BASE_SOURCE_KEYS
    if _BASE_SOURCE_KEYS is None:
        _BASE_SOURCE_KEYS = set(parse_js_keys("sources.js", r'^\s{2}([A-Za-z0-9_]+):\s*\{'))
    return _BASE_SOURCE_KEYS


_BASE_CATEGORY_LABELS: Optional[Dict[str, str]] = None


def base_category_labels() -> Dict[str, str]:
    """Liest key -> label aus js/categories.js (für Excel-Spaltenköpfe)."""
    global _BASE_CATEGORY_LABELS
    if _BASE_CATEGORY_LABELS is None:
        labels: Dict[str, str] = {}
        try:
            text = (BASE_DIR / "js" / "categories.js").read_text(encoding="utf-8")
            for key, label in re.findall(r'key:\s*"([^"]+)"\s*,\s*label:\s*"([^"]+)"', text):
                labels[key] = label
        except OSError:
            pass
        _BASE_CATEGORY_LABELS = labels
    return _BASE_CATEGORY_LABELS


class SharedStore:
    """Gemeinsamer, persistenter Zustand (Pflanzen, Kategorien, Werte, Listen).

    Wird als JSON-Datei atomar geschrieben. Ein Thread-Lock schützt parallele
    Anfragen im selben Prozess, fcntl.flock zusätzlich mehrere Prozesse.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()

    @staticmethod
    def empty_state() -> Dict[str, Any]:
        return {
            "version": 1,
            "updatedAt": None,
            "plants": [],
            "categories": [],
            "sources": {},
            "values": {},
            "lists": {},
            "profiles": {},
        }

    def load(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return self.empty_state()
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as err:
            raise ValueError(f"Gemeinsamer Zustand konnte nicht gelesen werden: {err}")
        if not isinstance(data, dict):
            raise ValueError("Gemeinsamer Zustand hat ungültiges Format.")
        state = self.empty_state()
        state.update(data)
        for key, typ in (("plants", list), ("categories", list), ("sources", dict),
                         ("values", dict), ("lists", dict), ("profiles", dict)):
            if not isinstance(state.get(key), typ):
                state[key] = typ()
        return state

    def save(self, state: Dict[str, Any]) -> str:
        updated_at = now_iso()
        state["updatedAt"] = updated_at
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".shared_state_", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(state, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            try:
                os.chmod(tmp_name, 0o644)
            except OSError:
                pass
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return updated_at

    def update(self, fn):
        """Führt fn(state) unter Lock aus, speichert und gibt fn-Ergebnis zurück."""
        with self._lock:
            lock_fh = None
            try:
                if fcntl is not None:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    lock_path = self.path.with_name(self.path.name + ".lock")
                    lock_fh = open(lock_path, "a+")
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
                state = self.load()
                result = fn(state)
                self.save(state)
                return result
            finally:
                if lock_fh is not None:
                    try:
                        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass
                    lock_fh.close()

    def signature(self) -> Tuple[int, int]:
        try:
            st = self.path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return (0, 0)


class ProblemsStore:
    """Speichert gemeldete Probleme (Web-Formular) atomar als JSON."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()

    def load(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return {"updatedAt": None, "problems": []}
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as err:
            raise ValueError(f"Problemmeldungen konnten nicht gelesen werden: {err}")
        if not isinstance(data, dict) or not isinstance(data.get("problems"), list):
            return {"updatedAt": None, "problems": []}
        return data

    def save(self, data: Dict[str, Any]) -> str:
        updated_at = now_iso()
        data["updatedAt"] = updated_at
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".problems_", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            try:
                os.chmod(tmp_name, 0o644)
            except OSError:
                pass
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return updated_at

    def update(self, fn):
        with self._lock:
            lock_fh = None
            try:
                if fcntl is not None:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    lock_fh = open(self.path.with_name(self.path.name + ".lock"), "a+")
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
                data = self.load()
                result = fn(data)
                self.save(data)
                return result
            finally:
                if lock_fh is not None:
                    try:
                        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass
                    lock_fh.close()

    def add(self, text: str, page: str = "", kind: str = "problem",
            source: str = "web") -> Dict[str, Any]:
        if kind not in ("problem", "feature"):
            kind = "problem"
        def apply(data: Dict[str, Any]) -> Dict[str, Any]:
            problem = {
                "id": "p_" + uuid.uuid4().hex[:10],
                "createdAt": now_iso(),
                "kind": kind,
                "text": text,
                "page": page,
                "status": "open",
                "source": source,
            }
            data.setdefault("problems", []).append(problem)
            return problem
        return self.update(apply)


class PlantDatabase:
    """Lädt flora_austriaca_full.json einmal und stellt Suche/Auflösung bereit."""

    def __init__(self, data_file: Path, overlay_state: Optional[Dict[str, Any]] = None) -> None:
        if not data_file.is_file():
            raise FileNotFoundError(f"Pflanzendatenbank nicht gefunden: {data_file}")
        with data_file.open("r", encoding="utf-8") as fh:
            plants = json.load(fh)
        if not isinstance(plants, list):
            raise ValueError("Pflanzendatenbank hat ungültiges Format (Liste erwartet).")
        plants = [p for p in plants if isinstance(p, dict)]

        # Overlay: ergänzte/geänderte Pflanzen und Werte benutzerdefinierter Kategorien
        if overlay_state:
            by_key = {plant_key(p): p for p in plants}
            for extra in overlay_state.get("plants") or []:
                if not isinstance(extra, dict) or not extra.get("scientificName"):
                    continue
                key = plant_key(extra)
                if key in by_key:
                    merged = dict(by_key[key])
                    merged.update(extra)
                    by_key[key] = merged
                else:
                    by_key[key] = dict(extra)
            plants = list(by_key.values())
            values = overlay_state.get("values") or {}
            for cat_key, mapping in values.items():
                if not isinstance(mapping, dict):
                    continue
                for p in plants:
                    key = plant_key(p)
                    if key in mapping:
                        p[cat_key] = mapping[key]

        self.plants: List[Dict[str, Any]] = plants

        self._by_code: Dict[str, List[Dict[str, Any]]] = {}
        self._by_edv: Dict[str, Dict[str, Any]] = {}
        self._sci_exact: Dict[str, List[Dict[str, Any]]] = {}
        self._german_exact: Dict[str, List[Dict[str, Any]]] = {}
        self._fuzzy_index: Dict[str, List[Dict[str, Any]]] = {}
        # (plant, code_lower, sci_norm, german_norm_full)
        self._index: List[tuple] = []

        for plant in self.plants:
            code = str(plant.get("code") or "").strip()
            edv = str(plant.get("edvCode") or "").strip()
            if code:
                self._by_code.setdefault(code.lower(), []).append(plant)
            if edv:
                self._by_edv[edv.lower()] = plant

            sci_norm = normalize_text(plant.get("scientificName"))
            ger_norm = normalize_text(plant.get("germanName"))
            if sci_norm:
                self._sci_exact.setdefault(sci_norm, []).append(plant)
                self._fuzzy_index.setdefault(sci_norm, []).append(plant)
            for token in self._german_tokens(plant):
                self._german_exact.setdefault(token, []).append(plant)
                self._fuzzy_index.setdefault(token, []).append(plant)
            self._index.append((plant, code.lower(), sci_norm, ger_norm))

        self._fuzzy_keys = list(self._fuzzy_index.keys())

    @staticmethod
    def _german_tokens(plant: Dict[str, Any]) -> List[str]:
        raw = str(plant.get("germanName") or "")
        tokens = []
        for part in re.split(r"[,;/]", raw):
            norm = normalize_text(part)
            if norm:
                tokens.append(norm)
        return tokens

    @staticmethod
    def pick_representative(plants: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Bei mehreren Einträgen mit gleichem Code: Hauptart statt Unterart."""
        def sort_key(p: Dict[str, Any]):
            sci = str(p.get("scientificName") or "")
            low = sci.lower()
            return (
                "subsp." in low or "var." in low or "agg." in low,
                " x " in f" {low} ",
                len(sci),
                str(p.get("edvCode") or ""),
            )
        return min(plants, key=sort_key)

    @staticmethod
    def public_info(plant: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "code": plant.get("code", ""),
            "scientificName": plant.get("scientificName", ""),
            "germanName": plant.get("germanName", ""),
            "family": plant.get("family", ""),
            "edvCode": str(plant.get("edvCode", "") or ""),
        }

    def _dedupe_by_code(self, plants: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        by_code: Dict[str, Dict[str, Any]] = {}
        for plant in plants:
            code = plant.get("code")
            if not code:
                continue
            if code in by_code:
                by_code[code] = self.pick_representative([by_code[code], plant])
            else:
                by_code[code] = plant
        return sorted(
            by_code.values(),
            key=lambda p: (
                "subsp." in str(p.get("scientificName") or "").lower(),
                str(p.get("scientificName") or ""),
            ),
        )

    def search(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        q_norm = normalize_text(query)
        if not q_norm:
            return []
        limit = max(1, min(int(limit), 50))
        q_compact = q_norm.replace(" ", "")
        tokens = [t for t in q_norm.split(" ") if t]

        scored = []
        for plant, code, sci_norm, ger_norm in self._index:
            rank: Optional[int] = None
            if code == q_compact:
                rank = 0
            elif len(q_compact) >= 2 and code.startswith(q_compact):
                rank = 1
            elif sci_norm == q_norm:
                rank = 2
            elif sci_norm.startswith(q_norm):
                rank = 3
            elif q_norm in sci_norm or q_compact in sci_norm.replace(" ", ""):
                rank = 4
            elif len(tokens) > 1 and all(t in sci_norm for t in tokens):
                rank = 5
            elif ger_norm and q_norm in ger_norm:
                rank = 6
            elif ger_norm and len(tokens) > 1 and all(t in ger_norm for t in tokens):
                rank = 7
            if rank is not None:
                sci = str(plant.get("scientificName") or "")
                scored.append(
                    (rank, "subsp." in sci.lower(), len(sci), sci, plant)
                )

        scored.sort(key=lambda x: x[:4])
        return [self.public_info(item[4]) for item in scored[:limit]]

    def resolve_name(self, raw_name: str) -> Dict[str, Any]:
        """Löst einen (evtl. fehlerhaften) Namen in eine Pflanze auf."""
        name = clean_name_input(raw_name)
        if not name:
            return {"status": "not_found", "input": raw_name}
        nn = normalize_text(name)
        compact = nn.replace(" ", "")
        if not nn:
            return {"status": "not_found", "input": raw_name}

        # 1) EDV-Code (nur Ziffern)
        if compact.isdigit():
            plant = self._by_edv.get(compact)
            if plant:
                return self._matched(raw_name, plant)

        # 2) 6-Buchstaben-Code
        if len(compact) == 6 and compact in self._by_code:
            plant = self.pick_representative(self._by_code[compact])
            return self._matched(raw_name, plant)

        # 3) Exakter wissenschaftlicher Name
        hits = self._sci_exact.get(nn)
        if hits:
            return self._from_hits(raw_name, hits)

        # 4) Exakter deutscher Name
        hits = self._german_exact.get(nn)
        if hits:
            return self._from_hits(raw_name, hits)

        # 5) Teilstring im wissenschaftlichen Namen
        if len(nn) >= 3:
            hits = [p for (p, _c, sci_norm, _g) in self._index if nn in sci_norm]
            if hits:
                return self._from_hits(raw_name, hits)

        # 6) Alle Wörter im wissenschaftlichen Namen (Reihenfolge egal)
        tokens = [t for t in nn.split(" ") if len(t) >= 3]
        if len(tokens) >= 2:
            hits = [
                p for (p, _c, sci_norm, _g) in self._index
                if all(t in sci_norm for t in tokens)
            ]
            if hits:
                return self._from_hits(raw_name, hits)

            # 7) Alle Wörter im deutschen Namen
            hits = [
                p for (p, _c, _sci_norm, ger_norm) in self._index
                if ger_norm and all(t in ger_norm for t in tokens)
            ]
            if hits:
                return self._from_hits(raw_name, hits)

        # 8) Teilstring im deutschen Namen
        if len(nn) >= 3:
            hits = [
                p for (p, _c, _sci_norm, ger_norm) in self._index
                if ger_norm and nn in ger_norm
            ]
            if hits:
                return self._from_hits(raw_name, hits)

        # 9) Fuzzy-Treffer (kleine Tipp-/Lesefehler)
        hits = self._fuzzy(nn)
        if hits:
            return self._from_hits(raw_name, hits)

        return {"status": "not_found", "input": raw_name}

    def _fuzzy(self, nn: str) -> List[Dict[str, Any]]:
        if len(nn) < 4:
            return []
        matches = difflib.get_close_matches(nn, self._fuzzy_keys, n=5, cutoff=0.82)
        hits: List[Dict[str, Any]] = []
        for key in matches:
            hits.extend(self._fuzzy_index[key])
        return hits

    def _matched(self, raw_name: str, plant: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "status": "matched",
            "input": raw_name,
            "code": plant.get("code", ""),
            "scientificName": plant.get("scientificName", ""),
            "germanName": plant.get("germanName", ""),
            "edvCode": str(plant.get("edvCode", "") or ""),
        }

    def _from_hits(self, raw_name: str, hits: List[Dict[str, Any]]) -> Dict[str, Any]:
        unique = self._dedupe_by_code(hits)
        if len(unique) == 1:
            return self._matched(raw_name, unique[0])
        candidates = [self.public_info(p) for p in unique[:MAX_CANDIDATES]]
        return {
            "status": "ambiguous",
            "input": raw_name,
            "candidates": candidates,
            "candidate_count": len(unique),
        }

    def find_by_identifier(self, identifier: str) -> Optional[Dict[str, Any]]:
        """Exakter Code (6 Buchstaben) oder EDV-Code, sonst None."""
        ident = normalize_text(identifier).replace(" ", "")
        if not ident:
            return None
        if ident.isdigit():
            return self._by_edv.get(ident)
        if len(ident) == 6 and ident in self._by_code:
            return self.pick_representative(self._by_code[ident])
        return None


class ListStore:
    """Speichert die KI-Liste atomar in data/ki_liste.json."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Dict[str, Any]:
        if not self.path.is_file():
            return {"updatedAt": None, "items": []}
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as err:
            raise ValueError(f"KI-Liste konnte nicht gelesen werden: {err}")
        if isinstance(data, list):
            data = {"updatedAt": None, "items": data}
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ValueError("KI-Liste hat ungültiges Format.")
        items = [it for it in data["items"] if isinstance(it, dict) and it.get("code")]
        return {"updatedAt": data.get("updatedAt"), "items": items}

    def save(self, items: List[Dict[str, Any]], updated_at: Optional[str] = None) -> str:
        updated_at = updated_at or now_iso()
        payload = {"updatedAt": updated_at, "items": items}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Atomar schreiben: erst Temp-Datei im gleichen Ordner, dann ersetzen
        fd, tmp_name = tempfile.mkstemp(
            prefix=".ki_liste_", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            # mkstemp legt die Datei mit 0600 an; normale Leserechte setzen,
            # damit der Webserver die Datei ebenfalls lesen kann.
            try:
                os.chmod(tmp_name, 0o644)
            except OSError:
                pass
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        return updated_at


class PflanzenService:
    """Tool-Implementierung, unabhängig von der JSON-RPC-Transport-Schicht."""

    def __init__(self, data_file: Path, list_file: Path,
                 state_file: Optional[Path] = None,
                 problems_file: Optional[Path] = None,
                 public_url: Optional[str] = None) -> None:
        self.data_file = data_file
        self.list_file = list_file
        self.state_file = state_file or DEFAULT_STATE_FILE
        self.public_url = (public_url or os.environ.get("PFLANZEN_PUBLIC_URL") or "").rstrip("/")
        self.store = SharedStore(self.state_file)
        self.problems_store = ProblemsStore(problems_file or DEFAULT_PROBLEMS_FILE)
        self.list_mirror = ListStore(list_file)
        self._db: Optional[PlantDatabase] = None
        self._db_sig: Optional[Tuple[int, int]] = None
        # Schützt Datenbank-Cache und Datei-Schreibzugriffe bei parallelen
        # Anfragen (ThreadingHTTPServer).
        self.lock = threading.RLock()

    @property
    def db(self) -> PlantDatabase:
        # Datenbank erst beim ersten Tool-Aufruf laden (initialize bleibt schnell).
        # Ändert sich der gemeinsame Zustand, wird die Datenbank neu aufgebaut.
        with self.lock:
            sig = self.store.signature()
            if self._db is None or sig != self._db_sig:
                state = self.store.load()
                self._db = PlantDatabase(self.data_file, overlay_state=state)
                self._db_sig = sig
            return self._db

    @staticmethod
    def _item_key(item: Dict[str, Any]) -> str:
        return str(item.get("edvCode") or item.get("code") or "").lower()

    @staticmethod
    def _list_item(plant: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        item = {
            "code": plant.get("code", ""),
            "scientificName": plant.get("scientificName", ""),
            "edvCode": str(plant.get("edvCode", "") or ""),
            "germanName": plant.get("germanName", ""),
            "addedAt": now_iso(),
        }
        for field in ("biotoptyp", "rawName", "note"):
            if extra and extra.get(field):
                item[field] = str(extra[field]).strip()[:200]
        return item

    # --- Listen-Hilfsfunktionen -------------------------------------------

    def _ensure_list(self, state: Dict[str, Any], list_id: str,
                     create: bool = False, name: Optional[str] = None) -> Dict[str, Any]:
        lists = state.setdefault("lists", {})
        lst = lists.get(list_id)
        if isinstance(lst, dict):
            if not isinstance(lst.get("items"), list):
                lst["items"] = []
            lst.setdefault("id", list_id)
            lst.setdefault("name", name or list_id)
            lst.setdefault("mode", "manual")
            return lst
        if list_id == DEFAULT_LIST_ID or create:
            if list_id == DEFAULT_LIST_ID:
                state["default_list_deleted"] = False
            ts = now_iso()
            lst = {
                "id": list_id,
                "name": name or ("Standardliste" if list_id == DEFAULT_LIST_ID else list_id),
                "description": "",
                "mode": "manual",
                "createdAt": ts,
                "updatedAt": ts,
                "items": [],
            }
            lists[list_id] = lst
            return lst
        raise ValueError(
            f"Liste '{list_id}' nicht gefunden. Mit pflanzen_list_create anlegen "
            "oder pflanzen_list_list zeigt alle Listen."
        )

    def _list_summary(self, lst: Dict[str, Any]) -> Dict[str, Any]:
        mode = lst.get("mode", "manual")
        if mode == "all":
            try:
                count = len(self.db.plants)
            except Exception:
                count = len(lst.get("items") or [])
        else:
            count = len(lst.get("items") or [])
        return {
            "id": lst.get("id"),
            "name": lst.get("name"),
            "description": lst.get("description", ""),
            "mode": mode,
            "count": count,
            "updatedAt": lst.get("updatedAt"),
        }

    def _all_lists(self, state: Dict[str, Any]) -> List[Dict[str, Any]]:
        lists = state.get("lists") or {}
        result: List[Dict[str, Any]] = []
        if DEFAULT_LIST_ID not in lists and not state.get("default_list_deleted"):
            legacy = self.list_mirror.load() if self.list_file.is_file() else {"items": [], "updatedAt": None}
            if legacy.get("items") or not lists:
                result.append({
                    "id": DEFAULT_LIST_ID, "name": "Standardliste", "description": "",
                    "mode": "manual",
                    "count": len(legacy["items"]), "updatedAt": legacy.get("updatedAt"),
                })
        for list_id in sorted(lists, key=lambda x: (x != DEFAULT_LIST_ID, x)):
            lst = lists[list_id]
            if isinstance(lst, dict):
                result.append(self._list_summary(self._ensure_list(state, list_id)))
        return result

    def _mirror_default(self, lst: Dict[str, Any]) -> None:
        if lst.get("id") == DEFAULT_LIST_ID:
            self.list_mirror.save(lst.get("items") or [], updated_at=lst.get("updatedAt"))

    # --- Lesende Tools ----------------------------------------------------

    def tool_search(self, args: Dict[str, Any]) -> Dict[str, Any]:
        query = args.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("'query' muss ein nicht-leerer Text sein.")
        limit = args.get("limit", 10)
        if not isinstance(limit, int) or isinstance(limit, bool):
            raise ValueError("'limit' muss eine ganze Zahl sein.")
        results = self.db.search(query, limit=limit)
        return {"query": query, "count": len(results), "results": results}

    def tool_get(self, args: Dict[str, Any]) -> Dict[str, Any]:
        identifier = args.get("identifier")
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError("'identifier' muss ein Code oder EDV-Code sein.")
        plant = self.db.find_by_identifier(identifier)
        if not plant:
            return {"found": False, "identifier": identifier}
        detail: Dict[str, Any] = {"found": True}
        for field in DETAIL_FIELDS:
            value = plant.get(field)
            if value not in (None, ""):
                detail[field] = value
        detail["edvCode"] = str(plant.get("edvCode", "") or "")
        # Werte benutzerdefinierter Kategorien mit ausgeben
        state = self.store.load()
        custom_keys = [c.get("key") for c in state.get("categories", [])
                       if isinstance(c, dict) and c.get("key")]
        for key in custom_keys:
            value = plant.get(key)
            if value not in (None, ""):
                detail[key] = value
        if plant.get("_sources"):
            detail["_sources"] = plant.get("_sources")
        return detail

    def tool_get_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        list_id = args.get("list") or DEFAULT_LIST_ID
        if not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")
        state = self.store.load()
        lst = (state.get("lists") or {}).get(list_id)
        if not isinstance(lst, dict):
            if list_id == DEFAULT_LIST_ID:
                legacy = self.list_mirror.load() if self.list_file.is_file() else {"items": [], "updatedAt": None}
                return {
                    "list": list_id, "name": "Standardliste", "count": len(legacy["items"]),
                    "updatedAt": legacy.get("updatedAt"), "items": legacy["items"],
                }
            raise ValueError(f"Liste '{list_id}' nicht gefunden.")
        if lst.get("mode", "manual") == "all":
            items = [
                {
                    "code": p.get("code", ""),
                    "scientificName": p.get("scientificName", ""),
                    "edvCode": str(p.get("edvCode", "") or ""),
                    "germanName": p.get("germanName", ""),
                    "addedAt": None,
                }
                for p in self.db.plants
            ]
            return {
                "list": list_id,
                "name": lst.get("name", list_id),
                "description": lst.get("description", ""),
                "mode": "all",
                "count": len(items),
                "updatedAt": lst.get("updatedAt"),
                "items": items,
            }
        return {
            "list": list_id,
            "name": lst.get("name", list_id),
            "description": lst.get("description", ""),
            "mode": lst.get("mode", "manual"),
            "count": len(lst.get("items") or []),
            "updatedAt": lst.get("updatedAt"),
            "items": lst.get("items") or [],
        }

    # --- Listen schreiben -------------------------------------------------

    def _add_plants(self, list_id: str, plants: List[Dict[str, Any]],
                    clear_existing: bool,
                    extras: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
        extras = extras or {}

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            lst = self._ensure_list(state, list_id, create=(list_id == DEFAULT_LIST_ID))
            current = [] if clear_existing else list(lst.get("items") or [])
            items = list(current)
            existing_keys = {self._item_key(it) for it in items}
            added: List[Dict[str, Any]] = []
            already_present: List[str] = []
            for plant in plants:
                base_item = self._list_item(plant)
                key = self._item_key(base_item)
                extra = extras.get(key) or {}
                if key in existing_keys:
                    if extra:
                        for it in items:
                            if self._item_key(it) == key:
                                if extra.get("biotoptyp") and not it.get("biotoptyp"):
                                    it["biotoptyp"] = str(extra["biotoptyp"]).strip()[:200]
                                if extra.get("rawName") and not it.get("rawName"):
                                    it["rawName"] = str(extra["rawName"]).strip()[:200]
                                break
                    already_present.append(str(plant.get("code", "")))
                    continue
                if len(items) >= MAX_LIST_ENTRIES:
                    raise ValueError(
                        f"KI-Liste ist voll (max. {MAX_LIST_ENTRIES} Einträge)."
                    )
                item = self._list_item(plant, extra)
                items.append(item)
                existing_keys.add(key)
                added.append(item)
            ts = now_iso()
            lst["items"] = items
            lst["updatedAt"] = ts
            self._mirror_default(lst)
            return {
                "list": list_id,
                "list_name": lst.get("name", list_id),
                "added": added,
                "already_present": already_present,
                "count": len(items),
                "updatedAt": ts,
            }
        return self.store.update(apply)

    def tool_add_names(self, args: Dict[str, Any]) -> Dict[str, Any]:
        names = validate_string_list(args.get("names"), "names", max_items=500)
        clear_existing = bool(args.get("clear_existing", False))
        list_id = args.get("list") or DEFAULT_LIST_ID
        if not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")
        biotoptyp = args.get("biotoptyp")
        if biotoptyp is not None and not isinstance(biotoptyp, str):
            raise ValueError("'biotoptyp' muss ein Text sein.")
        biotoptyp = biotoptyp.strip()[:200] if isinstance(biotoptyp, str) else ""
        matched_plants: List[Dict[str, Any]] = []
        extras: Dict[str, Dict[str, Any]] = {}
        ambiguous: List[Dict[str, Any]] = []
        not_found: List[str] = []
        for raw_name in names:
            result = self.db.resolve_name(raw_name)
            if result["status"] == "matched":
                plant = self.db.find_by_identifier(str(result.get("edvCode") or "")) \
                    or self.db.find_by_identifier(str(result.get("code") or ""))
                if plant:
                    matched_plants.append(plant)
                    key = self._item_key(self._list_item(plant))
                    extra: Dict[str, Any] = {"rawName": raw_name}
                    if biotoptyp:
                        extra["biotoptyp"] = biotoptyp
                    extras.setdefault(key, extra)
            elif result["status"] == "ambiguous":
                ambiguous.append({
                    "input": raw_name,
                    "candidates": result.get("candidates", []),
                })
            else:
                not_found.append(raw_name)

        deduped: List[Dict[str, Any]] = []
        seen = set()
        for plant in matched_plants:
            key = self._item_key(self._list_item(plant))
            if key not in seen:
                seen.add(key)
                deduped.append(plant)

        result = self._add_plants(list_id, deduped, clear_existing, extras)
        result["ambiguous"] = ambiguous
        result["not_found"] = not_found
        return result

    def tool_add_codes(self, args: Dict[str, Any]) -> Dict[str, Any]:
        codes = validate_string_list(args.get("codes"), "codes", max_items=500)
        clear_existing = bool(args.get("clear_existing", False))
        list_id = args.get("list") or DEFAULT_LIST_ID
        if not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")
        biotoptyp = args.get("biotoptyp")
        if biotoptyp is not None and not isinstance(biotoptyp, str):
            raise ValueError("'biotoptyp' muss ein Text sein.")
        biotoptyp = biotoptyp.strip()[:200] if isinstance(biotoptyp, str) else ""
        plants: List[Dict[str, Any]] = []
        extras: Dict[str, Dict[str, Any]] = {}
        invalid: List[str] = []
        for code in codes:
            plant = self.db.find_by_identifier(code)
            if plant:
                plants.append(plant)
                if biotoptyp:
                    extras[self._item_key(self._list_item(plant))] = {"biotoptyp": biotoptyp}
            else:
                invalid.append(code)
        result = self._add_plants(list_id, plants, clear_existing, extras)
        result["invalid_codes"] = invalid
        return result

    def tool_add_entries(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Fügt strukturierte Einträge hinzu: {raw, name/code, biotoptyp}."""
        entries = args.get("entries")
        if not isinstance(entries, list) or not entries:
            raise ValueError("'entries' muss eine nicht-leere Liste von Objekten sein.")
        if len(entries) > 1000:
            raise ValueError("Zu viele Einträge (max. 1000).")
        clear_existing = bool(args.get("clear_existing", False))
        list_id = args.get("list") or DEFAULT_LIST_ID
        if not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")
        matched_plants: List[Dict[str, Any]] = []
        extras: Dict[str, Dict[str, Any]] = {}
        ambiguous: List[Dict[str, Any]] = []
        not_found: List[Dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("Jeder Eintrag in 'entries' muss ein Objekt sein.")
            raw = str(entry.get("raw") or entry.get("rawName") or "").strip()[:200]
            biotoptyp = str(entry.get("biotoptyp") or "").strip()[:200]
            ident = entry.get("code") or entry.get("edvCode")
            name = entry.get("name") or entry.get("scientificName") or raw
            plant = None
            if ident:
                plant = self.db.find_by_identifier(str(ident))
            if plant is None and name:
                res = self.db.resolve_name(str(name))
                if res["status"] == "matched":
                    plant = self.db.find_by_identifier(str(res.get("edvCode") or "")) \
                        or self.db.find_by_identifier(str(res.get("code") or ""))
                elif res["status"] == "ambiguous":
                    ambiguous.append({
                        "raw": raw or str(name),
                        "input": str(name),
                        "biotoptyp": biotoptyp,
                        "candidates": res.get("candidates", []),
                    })
                    continue
            if plant is None:
                not_found.append({"raw": raw or str(name), "input": str(name), "biotoptyp": biotoptyp})
                continue
            matched_plants.append(plant)
            key = self._item_key(self._list_item(plant))
            extra: Dict[str, Any] = {"rawName": raw or str(name)}
            if biotoptyp:
                extra["biotoptyp"] = biotoptyp
            extras.setdefault(key, extra)
        result = self._add_plants(list_id, matched_plants, clear_existing, extras)
        result["ambiguous"] = ambiguous
        result["not_found"] = not_found
        return result

    def tool_update_list_item(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Ändert einen Listeneintrag (Pflanze, Biotoptyp, Rohname) oder entfernt ihn."""
        list_id = args.get("list") or DEFAULT_LIST_ID
        if not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")
        if args.get("add") is True:
            ident = (args.get("identifier") or args.get("code") or args.get("edvCode")
                     or args.get("scientificName"))
            if not isinstance(ident, str) or not ident.strip():
                raise ValueError("Zum Hinzufügen wird 'identifier' (Code/Name) benötigt.")
            plant = self.db.find_by_identifier(ident)
            if plant is None:
                res = self.db.resolve_name(ident)
                if res.get("status") == "matched":
                    plant = self.db.find_by_identifier(str(res.get("edvCode") or "")) \
                        or self.db.find_by_identifier(str(res.get("code") or ""))
            if plant is None:
                raise ValueError(f"Pflanze '{ident}' nicht gefunden.")
            extra: Dict[str, Any] = {}
            if args.get("biotoptyp"):
                extra["biotoptyp"] = str(args["biotoptyp"]).strip()[:200]
            if args.get("rawName"):
                extra["rawName"] = str(args["rawName"]).strip()[:200]
            key = self._item_key(self._list_item(plant))
            res = self._add_plants(list_id, [plant], False, {key: extra} if extra else None)
            return {"updated": True, "added": res.get("added", []), "count": res.get("count")}

        code = args.get("code")
        edv = args.get("edvCode")
        raw = args.get("rawName") if not code and not edv else None

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            lst = self._ensure_list(state, list_id, create=(list_id == DEFAULT_LIST_ID))
            items = list(lst.get("items") or [])
            idx = None
            for i, it in enumerate(items):
                if edv and str(it.get("edvCode") or "").lower() == str(edv).lower():
                    idx = i
                    break
                if code and (
                    str(it.get("code") or "").lower() == str(code).lower()
                    or str(it.get("edvCode") or "").lower() == str(code).lower()
                    or str(it.get("scientificName") or "").lower() == str(code).lower()
                ):
                    idx = i
                    break
                if raw and str(it.get("rawName") or "").lower() == str(raw).lower():
                    idx = i
                    break
            if idx is None:
                raise ValueError("Eintrag nicht in der Liste gefunden.")
            item = items[idx]
            ts = now_iso()
            if args.get("remove") is True:
                removed = items.pop(idx)
                lst["items"] = items
                lst["updatedAt"] = ts
                self._mirror_default(lst)
                return {"updated": True, "removed": removed, "count": len(items), "updatedAt": ts}
            new_ident = (args.get("new_code") or args.get("new_edvCode")
                         or args.get("new_scientificName"))
            if new_ident:
                plant = self.db.find_by_identifier(str(new_ident))
                if plant is None:
                    res = self.db.resolve_name(str(new_ident))
                    if res.get("status") == "matched":
                        plant = self.db.find_by_identifier(str(res.get("edvCode") or "")) \
                            or self.db.find_by_identifier(str(res.get("code") or ""))
                if plant is None:
                    raise ValueError(f"Pflanze '{new_ident}' nicht gefunden.")
                replacement = self._list_item(plant, {
                    "biotoptyp": item.get("biotoptyp"),
                    "rawName": item.get("rawName"),
                    "note": item.get("note"),
                })
                replacement["addedAt"] = item.get("addedAt") or replacement["addedAt"]
                item = replacement
                items[idx] = item
            for field in ("biotoptyp", "rawName", "note"):
                if field in args and args.get(field) is not None:
                    val = str(args.get(field)).strip()[:200]
                    if val:
                        item[field] = val
                    else:
                        item.pop(field, None)
            lst["items"] = items
            lst["updatedAt"] = ts
            self._mirror_default(lst)
            return {"updated": True, "item": item, "count": len(items), "updatedAt": ts}

        return self.store.update(apply)

    def tool_remove_codes(self, args: Dict[str, Any]) -> Dict[str, Any]:
        codes = validate_string_list(args.get("codes"), "codes", max_items=500)
        list_id = args.get("list") or DEFAULT_LIST_ID
        if not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")
        remove_keys = set()
        invalid: List[str] = []
        for code in codes:
            plant = self.db.find_by_identifier(code)
            if plant:
                remove_keys.add(self._item_key(self._list_item(plant)))
            elif normalize_text(code).replace(" ", ""):
                remove_keys.add(normalize_text(code).replace(" ", ""))
            else:
                invalid.append(code)

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            lst = self._ensure_list(state, list_id, create=(list_id == DEFAULT_LIST_ID))
            kept = []
            removed: List[str] = []
            for item in lst.get("items") or []:
                keys = {
                    self._item_key(item),
                    str(item.get("code") or "").lower(),
                    str(item.get("edvCode") or "").lower(),
                }
                if keys & remove_keys:
                    removed.append(str(item.get("code", "")))
                else:
                    kept.append(item)
            ts = now_iso()
            lst["items"] = kept
            lst["updatedAt"] = ts
            self._mirror_default(lst)
            return {
                "list": list_id,
                "removed": removed,
                "not_in_list": [c for c in codes if c not in removed and c not in invalid],
                "invalid_codes": invalid,
                "count": len(kept),
                "updatedAt": ts,
            }
        return self.store.update(apply)

    def tool_clear_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        if args.get("confirm") is not True:
            raise ValueError(
                "Zum Leeren der Liste muss 'confirm' auf true gesetzt werden."
            )
        list_id = args.get("list") or DEFAULT_LIST_ID
        if not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            lst = self._ensure_list(state, list_id, create=(list_id == DEFAULT_LIST_ID))
            ts = now_iso()
            lst["items"] = []
            lst["updatedAt"] = ts
            self._mirror_default(lst)
            return {"list": list_id, "cleared": True, "count": 0, "updatedAt": ts}
        return self.store.update(apply)

    # --- Listen verwalten ------------------------------------------------

    def tool_list_create(self, args: Dict[str, Any]) -> Dict[str, Any]:
        name = args.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("'name' muss ein nicht-leerer Text sein.")
        name = name.strip()[:120]
        list_id = args.get("id") or slugify_key(name)
        if not isinstance(list_id, str) or not CATEGORY_KEY_RE.match(list_id):
            raise ValueError("Ungültige Listen-ID (erlaubt: Buchstaben, Ziffern, _).")
        description = args.get("description") or ""
        if not isinstance(description, str):
            raise ValueError("'description' muss ein Text sein.")
        mode = args.get("mode") or "manual"
        if mode not in ("manual", "all"):
            raise ValueError("'mode' muss 'manual' (nur eingetragene Pflanzen) oder 'all' (alle Pflanzen der Datenbank, inkl. später hinzugefügter) sein.")

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            lists = state.setdefault("lists", {})
            if list_id in lists or list_id == DEFAULT_LIST_ID:
                raise ValueError(f"Liste '{list_id}' existiert bereits.")
            ts = now_iso()
            lst = {
                "id": list_id, "name": name, "description": description[:500],
                "mode": mode,
                "createdAt": ts, "updatedAt": ts, "items": [],
            }
            lists[list_id] = lst
            return {"created": True, **self._list_summary(lst)}
        return self.store.update(apply)

    def tool_save_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Legt eine Liste an oder überschreibt sie mit den übergebenen Pflanzen."""
        name = args.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("'name' muss ein nicht-leerer Text sein.")
        name = name.strip()[:120]
        list_id = args.get("id") or slugify_key(name)
        if not isinstance(list_id, str) or not CATEGORY_KEY_RE.match(list_id):
            raise ValueError("Ungültige Listen-ID (erlaubt: Buchstaben, Ziffern, _).")
        description = args.get("description") or ""
        if not isinstance(description, str):
            raise ValueError("'description' muss ein Text sein.")
        mode = args.get("mode") or "manual"
        if mode not in ("manual", "all"):
            raise ValueError("'mode' muss 'manual' oder 'all' sein.")
        overwrite = bool(args.get("overwrite", False))
        if list_id == DEFAULT_LIST_ID and not overwrite:
            raise ValueError(
                "Die Standardliste 'ki' kann nur mit overwrite=true überschrieben werden."
            )
        raw_items = args.get("items") or []
        if not isinstance(raw_items, list):
            raise ValueError("'items' muss eine Liste von Codes/EDV-Codes sein.")
        if len(raw_items) > MAX_LIST_ENTRIES:
            raise ValueError(f"Zu viele Einträge (max. {MAX_LIST_ENTRIES}).")

        db = self.db
        plants: List[Dict[str, Any]] = []
        extras: Dict[str, Dict[str, Any]] = {}
        invalid: List[str] = []
        seen = set()
        for item in raw_items:
            extra: Dict[str, Any] = {}
            if isinstance(item, dict):
                ident = item.get("edvCode") or item.get("code") or item.get("scientificName")
                for field in ("biotoptyp", "rawName", "note"):
                    if item.get(field):
                        extra[field] = str(item[field]).strip()[:200]
            else:
                ident = item
            if not isinstance(ident, str) or not ident.strip():
                invalid.append(str(item))
                continue
            plant = db.find_by_identifier(ident)
            if plant is None:
                res = db.resolve_name(ident)
                if res.get("status") == "matched":
                    plant = db.find_by_identifier(str(res.get("edvCode") or "")) \
                        or db.find_by_identifier(str(res.get("code") or ""))
            if plant is None:
                invalid.append(ident)
                continue
            key = self._item_key(self._list_item(plant))
            if key in seen:
                continue
            seen.add(key)
            plants.append(plant)
            if extra:
                extras[key] = extra

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            nonlocal list_id
            lists = state.setdefault("lists", {})
            existing = lists.get(list_id)
            if existing is None and overwrite:
                for lid, cand in lists.items():
                    if (isinstance(cand, dict)
                            and str(cand.get("name", "")).strip().lower() == name.strip().lower()):
                        list_id = lid
                        existing = cand
                        break
            if existing is not None and not overwrite:
                raise ValueError(
                    f"Liste '{name}' existiert bereits. Zum Überschreiben overwrite=true setzen."
                )
            ts = now_iso()
            if list_id == DEFAULT_LIST_ID:
                state["default_list_deleted"] = False
            if isinstance(existing, dict):
                lst = existing
                lst["name"] = name
                lst["description"] = description[:500]
                lst["mode"] = mode
                lst["updatedAt"] = ts
                status = "updated"
            else:
                lst = {
                    "id": list_id, "name": name, "description": description[:500],
                    "mode": mode,
                    "createdAt": ts, "updatedAt": ts, "items": [],
                }
                lists[list_id] = lst
                status = "created"
            old_items: Dict[str, Dict[str, Any]] = {}
            if isinstance(existing, dict):
                for it in existing.get("items") or []:
                    if isinstance(it, dict):
                        old_items[self._item_key(it)] = it
            new_items: List[Dict[str, Any]] = []
            if mode == "manual":
                for p in plants:
                    key = self._item_key(self._list_item(p))
                    extra = dict(extras.get(key) or {})
                    old = old_items.get(key)
                    if old:
                        for field in ("biotoptyp", "rawName", "note"):
                            if not extra.get(field) and old.get(field):
                                extra[field] = old[field]
                    new_items.append(self._list_item(p, extra))
            lst["items"] = new_items
            self._mirror_default(lst)
            return {
                "status": status,
                **self._list_summary(lst),
                "invalid_items": invalid,
                "saved_items": len(plants),
            }
        return self.store.update(apply)

    def tool_list_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        state = self.store.load()
        lists = self._all_lists(state)
        return {"count": len(lists), "lists": lists}

    def tool_list_delete(self, args: Dict[str, Any]) -> Dict[str, Any]:
        list_id = args.get("id")
        if not isinstance(list_id, str) or not list_id:
            raise ValueError("'id' muss eine Listen-ID sein.")
        if args.get("confirm") is not True:
            raise ValueError("Zum Löschen muss 'confirm' auf true gesetzt werden.")

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            lists = state.setdefault("lists", {})
            if list_id not in lists:
                raise ValueError(f"Liste '{list_id}' nicht gefunden.")
            del lists[list_id]
            if list_id == DEFAULT_LIST_ID:
                # Spiegel leeren und merken, dass die Standardliste bewusst
                # gelöscht wurde (sonst taucht sie aus der Altdatei wieder auf).
                state["default_list_deleted"] = True
                self.list_mirror.save([], updated_at=now_iso())
            return {"deleted": True, "id": list_id}
        return self.store.update(apply)

    # --- Pflanzen & Kategorien erweitern ---------------------------------

    def tool_add_plants(self, args: Dict[str, Any]) -> Dict[str, Any]:
        raw_plants = args.get("plants")
        if not isinstance(raw_plants, list) or not raw_plants:
            raise ValueError("'plants' muss eine nicht-leere Liste von Pflanzen-Objekten sein.")
        if len(raw_plants) > MAX_PLANTS_PER_CALL:
            raise ValueError(f"Zu viele Pflanzen (max. {MAX_PLANTS_PER_CALL}).")

        db = self.db
        existing_by_edv = {str(p.get("edvCode") or "").lower(): p for p in db.plants if p.get("edvCode")}
        existing_by_sci = {normalize_text(p.get("scientificName")): p for p in db.plants if p.get("scientificName")}
        used_edv = set(existing_by_edv.keys())

        def next_edv() -> str:
            n = 10001
            while True:
                cand = f"C{n:05d}"
                if cand.lower() not in used_edv:
                    used_edv.add(cand.lower())
                    return cand
                n += 1

        prepared: List[Dict[str, Any]] = []
        for idx, raw in enumerate(raw_plants):
            if not isinstance(raw, dict):
                raise ValueError(f"Pflanze #{idx + 1} muss ein Objekt sein.")
            sci = raw.get("scientificName")
            if not isinstance(sci, str) or not sci.strip():
                raise ValueError(f"Pflanze #{idx + 1}: 'scientificName' fehlt.")
            sci = re.sub(r"\s+", " ", sci.strip())[:200]
            sci_norm = normalize_text(sci)
            base = existing_by_sci.get(sci_norm)
            plant: Dict[str, Any] = {}
            if base:
                plant.update(base)
            for field in ("code", "edvCode", "author", "family", "genus", "germanName",
                          "synonyms", "status", "lebensform", "lebensraum", "bluetezeit"):
                val = raw.get(field)
                if val is not None:
                    if not isinstance(val, str):
                        val = str(val)
                    plant[field] = val.strip()[:2000]
            plant["scientificName"] = sci
            if not plant.get("genus"):
                plant["genus"] = sci.split(" ")[0]
            if not plant.get("code"):
                parts = [p for p in re.split(r"\s+", sci) if p]
                genus = re.sub(r"[^A-Za-z]", "", parts[0])[:3]
                epithet = re.sub(r"[^A-Za-z]", "", parts[1])[:3] if len(parts) > 1 else "sp"
                code = (genus + epithet).ljust(6, "x")[:6]
                plant["code"] = code[:1].upper() + code[1:].lower()
            if not plant.get("edvCode"):
                plant["edvCode"] = next_edv()
            else:
                used_edv.add(str(plant["edvCode"]).lower())
            # Zusätzliche Felder (z.B. benutzerdefinierte Kategorien) übernehmen
            for field, val in raw.items():
                if field in plant or field in ("scientificName",):
                    continue
                if isinstance(val, (str, int, float, bool)) or val is None:
                    plant[field] = val.strip()[:2000] if isinstance(val, str) else val
            prepared.append(plant)

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            overlay = state.setdefault("plants", [])
            by_key = {plant_key(p): i for i, p in enumerate(overlay) if isinstance(p, dict)}
            added: List[Dict[str, Any]] = []
            updated: List[Dict[str, Any]] = []
            for plant in prepared:
                key = plant_key(plant)
                if key in by_key:
                    overlay[by_key[key]].update(plant)
                    updated.append(plant)
                else:
                    by_key[key] = len(overlay)
                    overlay.append(plant)
                    added.append(plant)
            return {
                "added": [{"code": p.get("code"), "edvCode": p.get("edvCode"),
                           "scientificName": p.get("scientificName")} for p in added],
                "updated": [{"code": p.get("code"), "edvCode": p.get("edvCode"),
                             "scientificName": p.get("scientificName")} for p in updated],
                "count": len(overlay),
            }
        return self.store.update(apply)

    def tool_add_category(self, args: Dict[str, Any]) -> Dict[str, Any]:
        label = args.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ValueError("'label' muss ein nicht-leerer Text sein.")
        label = label.strip()[:200]
        key = args.get("key") or slugify_key(label)
        if not isinstance(key, str) or not CATEGORY_KEY_RE.match(key):
            raise ValueError("Ungültiger 'key' (erlaubt: Buchstaben, Ziffern, _, max. 61 Zeichen).")
        update_existing = bool(args.get("update_existing", False))
        if key in base_category_keys() and not update_existing:
            raise ValueError(
                f"Kategorie '{key}' existiert bereits in der Basis. "
                "Zum Ändern von Metadaten (z.B. missing_label/missing_note) update_existing=true setzen."
            )
        group = args.get("group") or "Benutzerdefiniert"
        if not isinstance(group, str):
            raise ValueError("'group' muss ein Text sein.")
        source = args.get("source") or key
        if not isinstance(source, str) or not CATEGORY_KEY_RE.match(source):
            raise ValueError("Ungültige 'source'-ID.")
        default_on = bool(args.get("defaultOn", False))
        description = args.get("description") or ""
        if not isinstance(description, str):
            raise ValueError("'description' muss ein Text sein.")
        source_info = args.get("source_info")
        if source_info is not None and not isinstance(source_info, dict):
            raise ValueError("'source_info' muss ein Objekt sein.")
        missing_label = args.get("missing_label")
        if missing_label is not None and not isinstance(missing_label, str):
            raise ValueError("'missing_label' muss ein Text sein.")
        missing_note = args.get("missing_note")
        if missing_note is not None and not isinstance(missing_note, str):
            raise ValueError("'missing_note' muss ein Text sein.")
        folder = args.get("folder") or "core"
        if folder not in ("core", "more", "archive"):
            raise ValueError("'folder' muss 'core', 'more' oder 'archive' sein.")
        missing_policy = args.get("missing_policy") or "unknown"
        if missing_policy not in ("unknown", "not_endangered", "custom"):
            raise ValueError("'missing_policy' muss 'unknown', 'not_endangered' oder 'custom' sein.")
        if missing_policy == "not_endangered":
            if missing_label is None:
                missing_label = "nicht gefährdet"
            if missing_note is None:
                missing_note = "Nicht im Dokument vorhanden – als nicht gefährdet gewertet"
        elif missing_policy == "unknown":
            if missing_label is None:
                missing_label = "?"
            if missing_note is None:
                missing_note = "Nicht im Dokument vorhanden – unbekannt"

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            categories = state.setdefault("categories", [])
            existing = next((c for c in categories if isinstance(c, dict) and c.get("key") == key), None)
            cat = {
                "key": key, "label": label, "group": group, "folder": folder, "source": source,
                "defaultOn": default_on, "description": description[:1000],
                "missing_policy": missing_policy,
            }
            if missing_label is not None:
                cat["missing_label"] = missing_label.strip()[:50]
            elif existing is None:
                cat["missing_label"] = "?"
            if missing_note is not None:
                cat["missing_note"] = missing_note.strip()[:500]
            elif existing is None:
                cat["missing_note"] = "Nicht im Dokument vorhanden – unbekannt"
            if existing is not None:
                existing.update(cat)
                status = "updated"
            else:
                categories.append(cat)
                status = "created"
            if source not in base_source_keys():
                sources = state.setdefault("sources", {})
                src = sources.get(source, {})
                if source_info:
                    for f in ("name", "url", "citation", "license", "description"):
                        if source_info.get(f) is not None:
                            src[f] = str(source_info.get(f))[:2000]
                src.setdefault("name", source)
                src.setdefault("url", "")
                src.setdefault("citation", description or label)
                src.setdefault("license", "")
                src.setdefault("description", description)
                sources[source] = src
            return {"status": status, "category": cat}
        return self.store.update(apply)

    @staticmethod
    def _clean_value(value: Any) -> Any:
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()[:4000]
        if isinstance(value, (int, float, bool)):
            return value
        return json.dumps(value, ensure_ascii=False)[:4000]

    @staticmethod
    def _value_meta(entry: Dict[str, Any]) -> Dict[str, Any]:
        """Baut den gespeicherten Wert inkl. optionaler Quellen-/Seitenangaben."""
        raw_value = entry.get("value")
        meta: Dict[str, Any] = {}
        if isinstance(raw_value, dict) and "value" in raw_value:
            meta.update({k: v for k, v in raw_value.items() if k != "value"})
            raw_value = raw_value.get("value")
        for field in ("source", "url", "page", "note", "citation", "evidence"):
            if entry.get(field) is not None:
                meta[field] = entry.get(field)
        value = PflanzenService._clean_value(raw_value)
        if not meta:
            return value
        clean_meta: Dict[str, Any] = {"value": value}
        for field, val in meta.items():
            if val is None or val == "":
                continue
            if field == "evidence" and str(val).strip() not in ("source", "manual", "uncertain"):
                continue
            if isinstance(val, (int, float, bool)):
                clean_meta[field] = val
            else:
                clean_meta[field] = str(val).strip()[:2000]
        return clean_meta

    @staticmethod
    def _display_value(value: Any) -> str:
        if isinstance(value, dict) and "value" in value:
            value = value.get("value")
        if value is None:
            return ""
        return str(value).strip()

    def tool_set_values(self, args: Dict[str, Any]) -> Dict[str, Any]:
        category = args.get("category")
        if not isinstance(category, str) or not category.strip():
            raise ValueError("'category' muss ein Kategorie-Schlüssel sein.")
        category = category.strip()
        state = self.store.load()
        custom_keys = {c.get("key") for c in state.get("categories", []) if isinstance(c, dict)}
        if category not in base_category_keys() and category not in custom_keys:
            raise ValueError(
                f"Kategorie '{category}' existiert nicht. Zuerst mit pflanzen_add_category anlegen."
            )
        raw_values = args.get("values")
        entries: List[Tuple[str, Any]] = []
        if isinstance(raw_values, dict):
            for k, v in raw_values.items():
                if isinstance(v, dict):
                    entry = dict(v)
                    entry.setdefault("value", entry.get("value"))
                    entries.append((str(k), entry))
                else:
                    entries.append((str(k), {"value": v}))
        elif isinstance(raw_values, list):
            for item in raw_values:
                if not isinstance(item, dict):
                    raise ValueError("Einträge in 'values' müssen Objekte sein.")
                ident = (item.get("identifier") or item.get("edvCode") or item.get("code")
                         or item.get("scientificName"))
                if not isinstance(ident, str) or not ident.strip():
                    raise ValueError("Jeder Eintrag braucht 'identifier' (oder code/edvCode/scientificName).")
                entries.append((ident.strip(), item))
        else:
            raise ValueError("'values' muss ein Objekt oder eine Liste von Einträgen sein.")
        if not entries:
            raise ValueError("'values' darf nicht leer sein.")
        if len(entries) > MAX_VALUES_PER_CALL:
            raise ValueError(f"Zu viele Werte (max. {MAX_VALUES_PER_CALL}).")

        db = self.db
        resolved: List[Tuple[str, Any]] = []
        not_found: List[str] = []
        ambiguous: List[Dict[str, Any]] = []
        for ident, entry in entries:
            plant = db.find_by_identifier(ident)
            if plant is None:
                res = db.resolve_name(ident)
                if res.get("status") == "matched":
                    plant = db.find_by_identifier(str(res.get("edvCode") or "")) \
                        or db.find_by_identifier(str(res.get("code") or ""))
                elif res.get("status") == "ambiguous":
                    ambiguous.append({"input": ident, "candidates": res.get("candidates", [])})
                    continue
            if plant is None:
                not_found.append(ident)
                continue
            resolved.append((plant_key(plant), self._value_meta(entry)))

        replace_all = bool(args.get("replace_all", False))

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            values = state.setdefault("values", {})
            if replace_all:
                mapping: Dict[str, Any] = {}
                values[category] = mapping
            else:
                mapping = values.setdefault(category, {})
            for key, value in resolved:
                mapping[key] = value
            return {
                "category": category,
                "set": len(resolved),
                "replace_all": replace_all,
                "not_found": not_found,
                "ambiguous": ambiguous,
                "total_values": len(mapping),
            }
        return self.store.update(apply)

    def tool_delete_value(self, args: Dict[str, Any]) -> Dict[str, Any]:
        category = args.get("category")
        if not isinstance(category, str) or not category.strip():
            raise ValueError("'category' muss ein Kategorie-Schlüssel sein.")
        category = category.strip()
        identifier = args.get("identifier")
        if not isinstance(identifier, str) or not identifier.strip():
            raise ValueError("'identifier' muss ein Code/EDV-Code/Name sein.")
        db = self.db
        plant = db.find_by_identifier(identifier)
        if plant is None:
            res = db.resolve_name(identifier)
            if res.get("status") == "matched":
                plant = db.find_by_identifier(str(res.get("edvCode") or "")) \
                    or db.find_by_identifier(str(res.get("code") or ""))
        if plant is None:
            raise ValueError(f"Pflanze '{identifier}' nicht gefunden.")
        pkey = plant_key(plant)

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            mapping = (state.get("values") or {}).get(category)
            deleted = False
            if isinstance(mapping, dict) and pkey in mapping:
                del mapping[pkey]
                deleted = True
            return {"deleted": deleted, "category": category, "plant": pkey}
        return self.store.update(apply)

    def tool_get_values(self, args: Dict[str, Any]) -> Dict[str, Any]:
        category = args.get("category")
        if not isinstance(category, str) or not category.strip():
            raise ValueError("'category' muss ein Kategorie-Schlüssel sein.")
        category = category.strip()
        state = self.store.load()
        mapping = (state.get("values") or {}).get(category)
        if not isinstance(mapping, dict):
            return {"category": category, "count": 0, "values": []}
        limit = args.get("limit", 1000)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("'limit' muss eine positive ganze Zahl sein.")
        limit = min(limit, MAX_VALUES_PER_CALL)
        db = self.db
        by_key = {plant_key(p): p for p in db.plants}
        result = []
        for key, value in list(mapping.items())[:limit]:
            plant = by_key.get(key, {})
            item = {
                "key": key,
                "code": plant.get("code", ""),
                "edvCode": str(plant.get("edvCode", "") or ""),
                "scientificName": plant.get("scientificName", ""),
                "value": value,
            }
            result.append(item)
        return {"category": category, "count": len(mapping), "values": result}

    def tool_get_missing_values(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Listet Pflanzen ohne (nicht-leeren) Wert für eine Kategorie."""
        category = args.get("category")
        if not isinstance(category, str) or not category.strip():
            raise ValueError("'category' muss ein Kategorie-Schlüssel sein.")
        category = category.strip()
        list_id = args.get("list")
        limit = args.get("limit", 200)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("'limit' muss eine positive ganze Zahl sein.")
        limit = min(limit, 1000)
        db = self.db
        if list_id:
            state = self.store.load()
            lst = (state.get("lists") or {}).get(list_id)
            if not isinstance(lst, dict):
                raise ValueError(f"Liste '{list_id}' nicht gefunden.")
            if lst.get("mode", "manual") == "all":
                plants = list(db.plants)
            else:
                by_edv = {str(p.get("edvCode") or ""): p for p in db.plants}
                by_code = {}
                for p in db.plants:
                    by_code.setdefault(str(p.get("code") or "").lower(), []).append(p)
                plants = []
                for it in lst.get("items") or []:
                    p = by_edv.get(str(it.get("edvCode") or ""))
                    if p is None:
                        hits = by_code.get(str(it.get("code") or "").lower())
                        p = hits[0] if hits else None
                    if p is not None:
                        plants.append(p)
        else:
            plants = list(db.plants)
        missing = []
        for p in plants:
            if not self._display_value(p.get(category)):
                missing.append({
                    "code": p.get("code", ""),
                    "edvCode": str(p.get("edvCode", "") or ""),
                    "scientificName": p.get("scientificName", ""),
                    "germanName": p.get("germanName", ""),
                })
        return {
            "category": category,
            "total": len(plants),
            "missing_count": len(missing),
            "missing": missing[:limit],
            "truncated": len(missing) > limit,
        }

    def tool_check_values(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Prüft, ob erwartete Werte (z.B. aus PDF) vollständig gespeichert sind."""
        category = args.get("category")
        if not isinstance(category, str) or not category.strip():
            raise ValueError("'category' muss ein Kategorie-Schlüssel sein.")
        category = category.strip()
        expected = args.get("expected")
        if not isinstance(expected, list) or not expected:
            raise ValueError("'expected' muss eine nicht-leere Liste von Bezeichnern oder {identifier, value}-Objekten sein.")
        if len(expected) > MAX_VALUES_PER_CALL:
            raise ValueError(f"Zu viele Einträge (max. {MAX_VALUES_PER_CALL}).")
        db = self.db
        missing: List[str] = []
        mismatch: List[Dict[str, Any]] = []
        unknown: List[str] = []
        checked = 0
        for item in expected:
            if isinstance(item, str):
                ident, expected_val = item, None
            elif isinstance(item, dict):
                ident = (item.get("identifier") or item.get("edvCode") or item.get("code")
                         or item.get("scientificName"))
                expected_val = item.get("value")
            else:
                raise ValueError("Einträge in 'expected' müssen Texte oder Objekte sein.")
            if not isinstance(ident, str) or not ident.strip():
                raise ValueError("Jeder Eintrag in 'expected' braucht einen Bezeichner.")
            plant = db.find_by_identifier(ident)
            if plant is None:
                res = db.resolve_name(ident)
                if res.get("status") == "matched":
                    plant = db.find_by_identifier(str(res.get("edvCode") or "")) \
                        or db.find_by_identifier(str(res.get("code") or ""))
            if plant is None:
                unknown.append(ident)
                continue
            checked += 1
            stored = self._display_value(plant.get(category))
            if not stored:
                missing.append(ident)
            elif expected_val is not None and str(expected_val).strip() != stored:
                mismatch.append({
                    "identifier": ident,
                    "expected": str(expected_val).strip(),
                    "stored": stored,
                    "scientificName": plant.get("scientificName", ""),
                })
        return {
            "category": category,
            "checked": checked,
            "ok": checked - len(missing) - len(mismatch),
            "missing": missing,
            "mismatch": mismatch,
            "unknown": unknown,
        }

    def tool_validate_lists(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """Prüft alle (oder eine) Listen: sind alle Pflanzen in der Datenbank?"""
        list_id = args.get("list")
        if list_id is not None and not isinstance(list_id, str):
            raise ValueError("'list' muss eine Listen-ID sein.")
        state = self.store.load()
        db = self.db
        by_edv = {str(p.get("edvCode") or "").lower(): p for p in db.plants if p.get("edvCode")}
        by_code: Dict[str, List[Dict[str, Any]]] = {}
        for p in db.plants:
            code = str(p.get("code") or "").lower()
            if code:
                by_code.setdefault(code, []).append(p)

        lists = state.get("lists") or {}
        if list_id is not None:
            if list_id not in lists:
                raise ValueError(f"Liste '{list_id}' nicht gefunden.")
            target_ids = [list_id]
        else:
            target_ids = list(lists.keys())

        results = []
        for lid in target_ids:
            lst = lists[lid]
            if not isinstance(lst, dict):
                continue
            if lst.get("mode", "manual") == "all":
                results.append({
                    "id": lid, "name": lst.get("name", lid), "mode": "all",
                    "count": len(db.plants), "found": len(db.plants),
                    "missing_count": 0, "missing": [], "duplicates": [],
                })
                continue
            items = [it for it in (lst.get("items") or []) if isinstance(it, dict)]
            found = 0
            missing = []
            seen = set()
            duplicates = []
            for it in items:
                edv = str(it.get("edvCode") or "").lower()
                code = str(it.get("code") or "").lower()
                plant = by_edv.get(edv) if edv else None
                if plant is None and code:
                    hits = by_code.get(code)
                    plant = hits[0] if hits else None
                if plant is None:
                    missing.append({
                        "code": it.get("code", ""),
                        "edvCode": it.get("edvCode", ""),
                        "scientificName": it.get("scientificName", ""),
                    })
                    continue
                found += 1
                key = plant_key(plant)
                if key in seen:
                    duplicates.append({
                        "code": plant.get("code", ""),
                        "edvCode": str(plant.get("edvCode", "") or ""),
                        "scientificName": plant.get("scientificName", ""),
                    })
                seen.add(key)
            results.append({
                "id": lid, "name": lst.get("name", lid),
                "mode": lst.get("mode", "manual"),
                "count": len(items), "found": found,
                "missing_count": len(missing), "missing": missing,
                "duplicates": duplicates,
            })
        return {"lists_checked": len(results), "all_ok": all(r["missing_count"] == 0 for r in results), "lists": results}

    def tool_report_problem(self, args: Dict[str, Any]) -> Dict[str, Any]:
        text = args.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("'text' muss eine nicht-leere Beschreibung sein.")
        text = text.strip()
        if len(text) > 5000:
            raise ValueError("'text' ist zu lang (max. 5000 Zeichen).")
        kind = args.get("kind") or "problem"
        if kind not in ("problem", "feature"):
            raise ValueError("'kind' muss 'problem' oder 'feature' sein.")
        page = args.get("page") or ""
        if not isinstance(page, str):
            page = str(page)
        problem = self.problems_store.add(text, page.strip()[:1000], kind=kind, source="mcp")
        return {"reported": True, "id": problem["id"], "problem": problem}

    def tool_get_problems(self, args: Dict[str, Any]) -> Dict[str, Any]:
        status = args.get("status", "open")
        if status is not None and not isinstance(status, str):
            raise ValueError("'status' muss ein Text sein ('open', 'resolved' oder 'all').")
        data = self.problems_store.load()
        problems = [p for p in data.get("problems", []) if isinstance(p, dict)]
        if status and status != "all":
            problems = [p for p in problems if p.get("status", "open") == status]
        return {"count": len(problems), "updatedAt": data.get("updatedAt"), "problems": problems}

    def tool_resolve_problem(self, args: Dict[str, Any]) -> Dict[str, Any]:
        problem_id = args.get("id")
        if not isinstance(problem_id, str) or not problem_id.strip():
            raise ValueError("'id' muss eine Problem-ID sein.")
        note = args.get("note") or ""
        if not isinstance(note, str):
            raise ValueError("'note' muss ein Text sein.")

        def apply(data: Dict[str, Any]) -> Dict[str, Any]:
            for p in data.get("problems", []):
                if isinstance(p, dict) and p.get("id") == problem_id:
                    p["status"] = "resolved"
                    p["resolvedAt"] = now_iso()
                    if note:
                        p["resolution"] = note.strip()[:2000]
                    return {"resolved": True, "problem": p}
            raise ValueError(f"Problem '{problem_id}' nicht gefunden.")
        return self.problems_store.update(apply)

    # --- Profile ----------------------------------------------------------

    def tool_profile_list(self, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        state = self.store.load()
        profiles = state.get("profiles") or {}
        items = [p for p in profiles.values() if isinstance(p, dict)]
        items.sort(key=lambda p: str(p.get("name") or p.get("id") or "").lower())
        return {"count": len(items), "profiles": items}

    def tool_profile_save(self, args: Dict[str, Any]) -> Dict[str, Any]:
        name = args.get("name") or args.get("label")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("'name' muss ein nicht-leerer Text sein.")
        name = name.strip()[:120]
        profile_id = args.get("id") or slugify_key(name)
        if not isinstance(profile_id, str) or not CATEGORY_KEY_RE.match(profile_id):
            raise ValueError("Ungültige Profil-ID (erlaubt: Buchstaben, Ziffern, _).")
        raw_cols = args.get("columns")
        if raw_cols is None:
            raw_cols = args.get("enabled")
        if not isinstance(raw_cols, list) or not raw_cols:
            raise ValueError("'columns' muss eine nicht-leere Liste von Kategorie-Schlüsseln sein.")
        columns: List[str] = []
        for c in raw_cols:
            if not isinstance(c, str) or not c.strip():
                raise ValueError("Alle Spalten in 'columns' müssen Texte sein.")
            if c.strip() not in columns:
                columns.append(c.strip())
        order = args.get("order")
        if isinstance(order, list):
            order = [str(o).strip() for o in order if isinstance(o, str) and o.strip()]
        else:
            order = []
        labels = args.get("labels") or args.get("columnLabels") or {}
        if not isinstance(labels, dict):
            raise ValueError("'labels' muss ein Objekt {spalte: Anzeigename} sein.")
        clean_labels = {str(k): str(v)[:120] for k, v in labels.items() if v}
        description = args.get("description") or ""
        if not isinstance(description, str):
            raise ValueError("'description' muss ein Text sein.")
        overwrite = args.get("overwrite", True) is not False

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            profiles = state.setdefault("profiles", {})
            if profile_id in profiles and not overwrite:
                raise ValueError(f"Profil '{profile_id}' existiert bereits (overwrite=true zum Ersetzen).")
            ts = now_iso()
            prof = {
                "id": profile_id,
                "name": name,
                "description": description[:500],
                "columns": columns,
                "order": order or columns,
                "labels": clean_labels,
                "updatedAt": ts,
            }
            profiles[profile_id] = prof
            return {"saved": True, "profile": prof}
        return self.store.update(apply)

    def tool_profile_delete(self, args: Dict[str, Any]) -> Dict[str, Any]:
        profile_id = args.get("id") or args.get("name")
        if not isinstance(profile_id, str) or not profile_id.strip():
            raise ValueError("'id' muss eine Profil-ID sein.")
        profile_id = profile_id.strip()

        def apply(state: Dict[str, Any]) -> Dict[str, Any]:
            profiles = state.setdefault("profiles", {})
            if profile_id not in profiles:
                raise ValueError(f"Profil '{profile_id}' nicht gefunden.")
            del profiles[profile_id]
            return {"deleted": True, "id": profile_id}
        return self.store.update(apply)

    # --- Excel-Export -----------------------------------------------------

    def _export_plants(self, list_id: Optional[str], codes: Optional[List[str]]):
        state = self.store.load()
        biotop_map: Dict[str, str] = {}
        list_items: Optional[List[Dict[str, Any]]] = None
        if list_id:
            lst = (state.get("lists") or {}).get(list_id)
            if isinstance(lst, dict):
                if lst.get("mode", "manual") == "all":
                    list_items = [
                        {"code": p.get("code", ""), "edvCode": str(p.get("edvCode") or ""),
                         "scientificName": p.get("scientificName", "")}
                        for p in self.db.plants
                    ]
                else:
                    list_items = [it for it in (lst.get("items") or []) if isinstance(it, dict)]
            elif list_id == DEFAULT_LIST_ID:
                legacy = self.list_mirror.load() if self.list_file.is_file() else {"items": []}
                list_items = [it for it in (legacy.get("items") or []) if isinstance(it, dict)]
            else:
                raise ValueError(f"Liste '{list_id}' nicht gefunden.")
            for it in list_items or []:
                if it.get("biotoptyp"):
                    key = str(it.get("edvCode") or it.get("code") or "").lower()
                    if key:
                        biotop_map[key] = str(it["biotoptyp"]).strip()[:200]

        def resolve_ident(ident: Any) -> Optional[Dict[str, Any]]:
            if not isinstance(ident, str) or not ident.strip():
                return None
            plant = self.db.find_by_identifier(ident.strip())
            if plant is None:
                res = self.db.resolve_name(ident.strip())
                if res.get("status") == "matched":
                    plant = self.db.find_by_identifier(str(res.get("edvCode") or "")) \
                        or self.db.find_by_identifier(str(res.get("code") or ""))
            return plant

        ordered: List[Dict[str, Any]] = []
        if isinstance(codes, list) and codes:
            for ident in codes:
                plant = resolve_ident(ident)
                if plant:
                    ordered.append(plant)
        elif list_items is not None:
            for it in list_items:
                plant = None
                if it.get("edvCode"):
                    plant = self.db.find_by_identifier(str(it["edvCode"]))
                if plant is None and it.get("code"):
                    plant = self.db.find_by_identifier(str(it["code"]))
                if plant is None and it.get("scientificName"):
                    plant = resolve_ident(str(it["scientificName"]))
                if plant:
                    ordered.append(plant)
        else:
            raise ValueError("'list' oder 'codes' muss angegeben sein.")
        return ordered, biotop_map

    def _export_columns(self, state: Dict[str, Any], profile_id: Optional[str],
                        columns: Optional[List[str]], column_labels: Optional[Dict[str, str]]):
        labels = dict(base_category_labels())
        missing: Dict[str, Tuple[str, str]] = {}
        for c in state.get("categories") or []:
            if isinstance(c, dict) and c.get("key"):
                labels[c["key"]] = c.get("label") or c["key"]
                missing[c["key"]] = (
                    c.get("missing_label") or "?",
                    c.get("missing_note") or "Nicht im Dokument vorhanden",
                )
        labels["biotoptyp"] = "Biotoptyp"
        profile = None
        if profile_id:
            profiles = state.get("profiles") or {}
            profile = profiles.get(profile_id)
            if profile is None:
                for pr in profiles.values():
                    if isinstance(pr, dict) and pr.get("name") == profile_id:
                        profile = pr
                        break
            if profile is None:
                raise ValueError(f"Profil '{profile_id}' nicht gefunden.")
        if profile:
            cols = profile.get("columns") or profile.get("enabled") or []
            labels.update(profile.get("labels") or profile.get("columnLabels") or {})
        elif isinstance(columns, list) and columns:
            cols = [str(c).strip() for c in columns if isinstance(c, str) and c.strip()]
        else:
            cols = ["scientificName", "germanName", "roteListeAT2022", "schutzStatusBL", "ffhAnhangLegal"]
        if isinstance(column_labels, dict):
            labels.update({str(k): str(v)[:120] for k, v in column_labels.items() if v})
        if not cols:
            raise ValueError("Keine Spalten angegeben.")
        return cols, labels, missing

    @staticmethod
    def _export_cell_value(plant: Dict[str, Any], key: str,
                           missing: Dict[str, Tuple[str, str]]) -> str:
        if key == "schutzStatusBL":
            status = plant.get("schutzStatus") or {}
            if isinstance(status, dict) and any(status.values()):
                legend = {"tg": "teilw.", "vg": "voll.", "gg": "gänz."}
                return "; ".join(f"{k}: {legend.get(v, v)}" for k, v in status.items() if v)
            return "—"
        if key == "ffhPrioritaet":
            return "Ja" if plant.get("ffhPrioritaet") else "—"
        if key == "link":
            if plant.get("edvCode"):
                return f"flora-austriaca.at/detail.php?edv_code={plant.get('edvCode')}"
            return "—"
        if key == "quellen":
            sources = plant.get("_sources") or {}
            if isinstance(sources, dict) and sources:
                return ", ".join(sorted({str(v) for v in sources.values() if v}))
            return "—"
        raw = plant.get(key)
        if isinstance(raw, dict) and "value" in raw:
            raw = raw.get("value")
        if raw is None or raw == "":
            if key in missing:
                return missing[key][0]
            return "—"
        return str(raw)

    def build_export_workbook(self, list_id: Optional[str] = None,
                              codes: Optional[List[str]] = None,
                              profile: Optional[str] = None,
                              columns: Optional[List[str]] = None,
                              column_labels: Optional[Dict[str, str]] = None):
        try:
            import openpyxl
            from openpyxl.styles import Alignment, Font, PatternFill
            from openpyxl.utils import get_column_letter
        except ImportError as err:  # pragma: no cover
            raise ValueError("Excel-Export benötigt das Python-Paket 'openpyxl'.") from err
        state = self.store.load()
        cols, labels, missing = self._export_columns(state, profile, columns, column_labels)
        plants, biotop_map = self._export_plants(list_id, codes)
        if not plants:
            raise ValueError("Keine Pflanzen zum Exportieren gefunden.")

        def bio_of(p: Dict[str, Any]) -> str:
            key = str(p.get("edvCode") or p.get("code") or "").lower()
            return biotop_map.get(key, "")

        has_bio = any(bio_of(p) for p in plants)
        groups: List[Tuple[str, List[Dict[str, Any]]]] = []
        if has_bio:
            grouped: Dict[str, List[Dict[str, Any]]] = {}
            order: List[str] = []
            for p in plants:
                b = bio_of(p) or "Ohne Biotoptyp"
                if b not in grouped:
                    grouped[b] = []
                    order.append(b)
                grouped[b].append(p)
            order = [b for b in order if b != "Ohne Biotoptyp"] + \
                    (["Ohne Biotoptyp"] if "Ohne Biotoptyp" in grouped else [])
            groups = [(b, grouped[b]) for b in order]
        else:
            title = "Artenliste"
            if list_id:
                lst = (state.get("lists") or {}).get(list_id)
                if isinstance(lst, dict) and lst.get("name"):
                    title = str(lst["name"])[:31]
            groups = [(title, plants)]

        used: set = set()

        def safe_sheet(name: str) -> str:
            clean = re.sub(r"[\[\]:*?/\\]", " ", str(name)).strip() or "Blatt"
            clean = clean[:31]
            base = clean
            i = 2
            while clean.lower() in used:
                suffix = f" ({i})"
                clean = base[:31 - len(suffix)] + suffix
                i += 1
            used.add(clean.lower())
            return clean

        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill("solid", fgColor="2E7D32")
        sheet_info: List[Dict[str, Any]] = []
        for title, group_plants in groups:
            ws = wb.create_sheet(safe_sheet(title))
            headers = [labels.get(c, c) for c in cols]
            ws.append(headers)
            for cell in ws[1]:
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(vertical="center")
            widths = [min(60, len(str(h)) + 2) for h in headers]
            for p in group_plants:
                row = []
                for i, c in enumerate(cols):
                    if c == "biotoptyp":
                        val = bio_of(p) or "—"
                    else:
                        val = self._export_cell_value(p, c, missing)
                    val = "" if val is None else str(val)
                    row.append(val)
                    widths[i] = min(60, max(widths[i], len(val) + 2))
                ws.append(row)
            ws.freeze_panes = "A2"
            for i, w in enumerate(widths, start=1):
                ws.column_dimensions[get_column_letter(i)].width = w
            sheet_info.append({"name": ws.title, "rows": len(group_plants)})
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue(), sheet_info, labels, cols

    def tool_export_excel(self, args: Dict[str, Any]) -> Dict[str, Any]:
        list_id = args.get("list")
        codes = args.get("codes")
        if list_id is not None and not isinstance(list_id, str):
            raise ValueError("'list' muss ein Text (Listen-ID) sein.")
        if codes is not None and not isinstance(codes, list):
            raise ValueError("'codes' muss eine Liste von Codes sein.")
        profile = args.get("profile")
        if profile is not None and not isinstance(profile, str):
            raise ValueError("'profile' muss eine Profil-ID oder ein Profilname sein.")
        columns = args.get("columns")
        if columns is not None and not isinstance(columns, list):
            raise ValueError("'columns' muss eine Liste von Kategorie-Schlüsseln sein.")
        column_labels = args.get("column_labels")
        if column_labels is not None and not isinstance(column_labels, dict):
            raise ValueError("'column_labels' muss ein Objekt sein.")
        data, sheet_info, labels, cols = self.build_export_workbook(
            list_id=list_id, codes=codes, profile=profile,
            columns=columns, column_labels=column_labels,
        )
        raw_name = args.get("filename")
        if isinstance(raw_name, str) and raw_name.strip():
            base = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name.strip())[:80]
        else:
            base = "pflanzen_export_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        if not base.lower().endswith(".xlsx"):
            base += ".xlsx"
        exports_dir = self.state_file.parent / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        filename = base
        counter = 2
        while (exports_dir / filename).exists():
            filename = base[:-5] + f"_{counter}.xlsx"
            counter += 1
        (exports_dir / filename).write_bytes(data)
        base_url = (args.get("base_url") or self.public_url or "").rstrip("/")
        url = f"{base_url}/exports/{filename}" if base_url else f"/exports/{filename}"
        return {
            "ok": True,
            "filename": filename,
            "url": url,
            "sheets": sheet_info,
            "columns": [{"key": c, "label": labels.get(c, c)} for c in cols],
            "count": sum(s["rows"] for s in sheet_info),
        }

    def tool_info(self, args: Dict[str, Any]) -> Dict[str, Any]:
        state = self.store.load()
        db = self.db
        return {
            "plant_count": len(db.plants),
            "added_plants": len(state.get("plants") or []),
            "custom_categories": [
                {"key": c.get("key"), "label": c.get("label"), "group": c.get("group"),
                 "source": c.get("source"), "missing_label": c.get("missing_label"),
                 "missing_note": c.get("missing_note"), "missing_policy": c.get("missing_policy")}
                for c in state.get("categories", []) if isinstance(c, dict)
            ],
            "value_categories": {
                k: len(v) for k, v in (state.get("values") or {}).items() if isinstance(v, dict)
            },
            "lists": self._all_lists(state),
            "updatedAt": state.get("updatedAt"),
        }


def list_tools() -> Dict[str, Any]:
    list_param = {
        "type": "string",
        "description": "Listen-ID (Standard: 'ki'). Eigene Listen mit pflanzen_list_create anlegen; pflanzen_list_list zeigt alle.",
    }
    return {
        "tools": [
            {
                "name": "pflanzen_search",
                "description": (
                    "Sucht Pflanzen in der PflanzenInfo-Datenbank (inkl. neu "
                    "hinzugefügter Pflanzen) nach Code, wissenschaftlichem oder "
                    "deutschem Namen. Nutze dies, um mehrdeutige oder unklare "
                    "Namen aufzulösen."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Suchbegriff, z.B. 'Corylus avellana', 'Hasel' oder 'Corave'"},
                        "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50, "description": "Max. Treffer"},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "pflanzen_get",
                "description": (
                    "Gibt Detaildaten zu einer Pflanze zurück (per 6-Buchstaben-Code "
                    "oder EDV-Code), inklusive Werten benutzerdefinierter Kategorien."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "identifier": {"type": "string", "description": "6-Buchstaben-Code (z.B. 'Corave') oder EDV-Code (z.B. '1010')"},
                    },
                    "required": ["identifier"],
                },
            },
            {
                "name": "pflanzen_get_list",
                "description": (
                    "Gibt eine Pflanzenliste zurück (Standard: 'ki'). Alle Listen "
                    "sind für alle Nutzer sichtbar."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {"list": list_param},
                },
            },
            {
                "name": "pflanzen_add_names",
                "description": (
                    "Übernimmt Pflanzennamen (z.B. aus handschriftlichen Notizen) in "
                    "eine Liste (Standard: 'ki'). Namen werden automatisch aufgelöst. "
                    "Mehrdeutige und nicht gefundene Namen werden zurückgemeldet: dann "
                    "mit pflanzen_search prüfen und die gewünschten Codes mit "
                    "pflanzen_add_codes eindeutig eintragen. clear_existing=true "
                    "ersetzt die komplette Liste. Änderungen gelten für alle Nutzer."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "names": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Liste der Pflanzennamen",
                        },
                        "clear_existing": {
                            "type": "boolean",
                            "default": False,
                            "description": "Wenn true, wird die Liste vorher geleert",
                        },
                        "list": list_param,
                    },
                    "required": ["names"],
                },
            },
            {
                "name": "pflanzen_add_codes",
                "description": (
                    "Fügt Pflanzen eindeutig über 6-Buchstaben-Code oder EDV-Code "
                    "zu einer Liste hinzu (Standard: 'ki'). clear_existing=true "
                    "ersetzt die komplette Liste. Änderungen gelten für alle Nutzer."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "codes": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Codes (z.B. ['Corave'] oder ['1010'])",
                        },
                        "clear_existing": {
                            "type": "boolean",
                            "default": False,
                            "description": "Wenn true, wird die Liste vorher geleert",
                        },
                        "list": list_param,
                    },
                    "required": ["codes"],
                },
            },
            {
                "name": "pflanzen_remove_codes",
                "description": "Entfernt Pflanzen (Code oder EDV-Code) aus einer Liste (Standard: 'ki').",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "codes": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Zu entfernende Codes",
                        },
                        "list": list_param,
                    },
                    "required": ["codes"],
                },
            },
            {
                "name": "pflanzen_clear_list",
                "description": "Leert eine Liste komplett (Standard: 'ki'). Nur mit confirm=true.",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "confirm": {"type": "boolean", "description": "Muss true sein"},
                        "list": list_param,
                    },
                    "required": ["confirm"],
                },
            },
            {
                "name": "pflanzen_list_create",
                "description": (
                    "Legt eine neue, für alle Nutzer sichtbare Pflanzenliste an "
                    "(z.B. für ein Projekt oder eine Kollegin)."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Anzeigename der Liste, z.B. 'Projekt Garten 2027'"},
                        "id": {"type": "string", "description": "Optional: Kurz-ID (Buchstaben/Ziffern/_), sonst aus Name abgeleitet"},
                        "description": {"type": "string", "description": "Optionale Beschreibung"},
                        "mode": {
                            "type": "string", "enum": ["manual", "all"], "default": "manual",
                            "description": "manual = nur explizit eingetragene Pflanzen; all = alle Pflanzen der Datenbank (automatisch inkl. später hinzugefügter)",
                        },
                    },
                    "required": ["name"],
                },
            },
            {
                "name": "pflanzen_list_list",
                "description": "Zeigt alle vorhandenen Listen mit Anzahl der Pflanzen.",
                "annotations": {"readOnlyHint": True},
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "pflanzen_list_delete",
                "description": "Löscht eine Liste (auch die Standardliste 'ki'). Nur mit confirm=true.",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "description": "Listen-ID"},
                        "confirm": {"type": "boolean", "description": "Muss true sein"},
                    },
                    "required": ["id", "confirm"],
                },
            },
            {
                "name": "pflanzen_add_plants",
                "description": (
                    "Fügt neue Pflanzen zur gemeinsamen Datenbank hinzu oder ergänzt "
                    "bestehende (Merge per EDV-Code/wissenschaftlichem Namen). "
                    "Pflichtfeld: scientificName. Optional: code (6 Buchstaben), "
                    "edvCode, germanName, family, genus, author, synonyms und weitere "
                    "Felder. Fehlende Codes werden automatisch erzeugt. Änderungen "
                    "gelten für alle Nutzer."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "plants": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "scientificName": {"type": "string"},
                                    "code": {"type": "string"},
                                    "edvCode": {"type": "string"},
                                    "germanName": {"type": "string"},
                                    "family": {"type": "string"},
                                    "genus": {"type": "string"},
                                    "author": {"type": "string"},
                                    "synonyms": {"type": "string"},
                                },
                                "required": ["scientificName"],
                            },
                            "description": "Liste neuer/zu ergänzender Pflanzen",
                        },
                    },
                    "required": ["plants"],
                },
            },
            {
                "name": "pflanzen_add_category",
                "description": (
                    "Legt eine neue gemeinsame Kategorie/Spalte an (z.B. 'Rote Liste "
                    "AT 2017') oder aktualisiert sie. Optional mit Quellenangabe "
                    "(source_info: name, url, citation, license, description). "
                    "Danach Werte mit pflanzen_set_values eintragen. Änderungen "
                    "gelten für alle Nutzer."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "description": "Anzeigename der Spalte, z.B. 'Rote Liste AT 2017'"},
                        "key": {"type": "string", "description": "Optional: technischer Schlüssel (Buchstaben/Ziffern/_), sonst aus label abgeleitet"},
                        "group": {"type": "string", "description": "Gruppe in der Spaltenliste, z.B. 'Schutz & Gefährdung'"},
                        "source": {"type": "string", "description": "Quellen-ID (z.B. 'roteListeAT2017')"},
                        "description": {"type": "string", "description": "Beschreibung der Kategorie"},
                        "defaultOn": {"type": "boolean", "description": "Spalte standardmäßig aktiviert"},
                        "missing_policy": {
                            "type": "string", "enum": ["unknown", "not_endangered", "custom"], "default": "unknown",
                            "description": "Was gilt für Pflanzen, die nicht im Dokument stehen (auch später neu hinzugefügte)? unknown = '?' + unbekannt; not_endangered = 'nicht gefährdet' + Hinweis; custom = eigene missing_label/missing_note",
                        },
                        "missing_label": {"type": "string", "description": "Anzeige, wenn kein Wert vorhanden ist (Standard bei unknown: '?', bei not_endangered: 'nicht gefährdet')"},
                        "missing_note": {"type": "string", "description": "Erklärung, warum kein Wert vorhanden ist"},
                        "update_existing": {"type": "boolean", "description": "Metadaten einer bestehenden Basis-Kategorie ändern (z.B. missing_note)"},
                        "source_info": {
                            "type": "object",
                            "description": "Quellenangabe: name, url, citation, license, description",
                            "properties": {
                                "name": {"type": "string"},
                                "url": {"type": "string"},
                                "citation": {"type": "string"},
                                "license": {"type": "string"},
                                "description": {"type": "string"},
                            },
                        },
                    },
                    "required": ["label"],
                },
            },
            {
                "name": "pflanzen_set_values",
                "description": (
                    "Setzt Werte einer (bestehenden oder neuen) Kategorie für viele "
                    "Pflanzen. 'values' als Objekt {Code/EDV-Code/Name: Wert} oder "
                    "Liste von {identifier|code|edvCode|scientificName, value, "
                    "source?, url?, page?, note?}. Mit url/page bekommt jeder Wert "
                    "einen Link zur PDF-Quelle und Seitenzahl. replace_all=true "
                    "ersetzt alle bisherigen Werte der Kategorie. Ideal, um z.B. "
                    "eine Rote Liste aus einem PDF einzutragen/zu aktualisieren. "
                    "Änderungen gelten für alle Nutzer."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "category": {"type": "string", "description": "Kategorie-Schlüssel (z.B. 'roteListeAT2017' oder 'roteListeAT2022')"},
                        "values": {
                            "description": "Objekt {Bezeichner: Wert} oder Liste von {identifier, value, source?, url?, page?, note?}",
                            "oneOf": [
                                {"type": "object"},
                                {"type": "array", "items": {"type": "object"}},
                            ],
                        },
                        "replace_all": {
                            "type": "boolean", "default": False,
                            "description": "Wenn true, werden alle bisherigen Werte dieser Kategorie vorher gelöscht",
                        },
                    },
                    "required": ["category", "values"],
                },
            },
            {
                "name": "pflanzen_get_values",
                "description": "Gibt die gesetzten Werte einer Kategorie zurück (zur Kontrolle).",
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "category": {"type": "string"},
                        "limit": {"type": "integer", "default": 1000, "minimum": 1, "maximum": 5000},
                    },
                    "required": ["category"],
                },
            },
            {
                "name": "pflanzen_get_missing_values",
                "description": (
                    "Listet Pflanzen ohne Wert für eine Kategorie auf (z.B. um zu "
                    "prüfen, ob alle Daten aus einem PDF übernommen wurden). "
                    "Optional auf eine Liste eingeschränkt."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "category": {"type": "string"},
                        "list": {"type": "string", "description": "Optional: nur Pflanzen dieser Liste prüfen"},
                        "limit": {"type": "integer", "default": 200, "minimum": 1, "maximum": 1000},
                    },
                    "required": ["category"],
                },
            },
            {
                "name": "pflanzen_check_values",
                "description": (
                    "Prüft, ob erwartete Werte (z.B. aus einem PDF) vollständig "
                    "gespeichert sind: meldet fehlende, abweichende und unbekannte "
                    "Pflanzen. 'expected' ist eine Liste von Bezeichnern oder "
                    "{identifier, value}-Objekten."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "category": {"type": "string"},
                        "expected": {
                            "type": "array",
                            "items": {"oneOf": [{"type": "string"}, {"type": "object"}]},
                            "description": "Erwartete Pflanzen (Code/EDV-Code/Name) oder {identifier, value}",
                        },
                    },
                    "required": ["category", "expected"],
                },
            },
            {
                "name": "pflanzen_validate_lists",
                "description": (
                    "Prüft alle (oder eine) Listen darauf, ob jede enthaltene Pflanze "
                    "in der Datenbank existiert. Meldet fehlende und doppelte Einträge."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "list": {"type": "string", "description": "Optional: nur diese Listen-ID prüfen"},
                    },
                },
            },
            {
                "name": "pflanzen_report_problem",
                "description": (
                    "Meldet ein Problem oder einen Feature-Wunsch an die "
                    "Entwicklung von PflanzenInfo. Nutze dies, wenn der Nutzer "
                    "einen Fehler findet ODER sich etwas wünscht, das mit den "
                    "vorhandenen Werkzeugen nicht umsetzbar ist (z.B. neue "
                    "Funktion, neue Datenquelle, andere Darstellung, neuer "
                    "Export). kind='problem' für Fehler, kind='feature' für "
                    "Wünsche. Beschreibe den Wunsch/das Problem klar und mit "
                    "Beispiel. Die Meldung wird automatisch vom Entwicklungssystem "
                    "aufgegriffen – so entwickelt sich PflanzenInfo durch "
                    "Nutzerwünsche weiter."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "Klare Beschreibung des Problems oder Wunsches"},
                        "kind": {"type": "string", "enum": ["problem", "feature"], "default": "problem"},
                        "page": {"type": "string", "description": "Optional: betroffene Seite/Liste/Kontext"},
                    },
                    "required": ["text"],
                },
            },
            {
                "name": "pflanzen_get_problems",
                "description": (
                    "Gibt gemeldete Probleme und Feature-Wünsche zurück "
                    "(Standard: offene; status='all' für alle)."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string", "enum": ["open", "resolved", "all"], "default": "open"},
                    },
                },
            },
            {
                "name": "pflanzen_resolve_problem",
                "description": "Markiert ein gemeldetes Problem als gelöst (mit optionaler Notiz).",
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string", "description": "Problem-ID, z.B. p_1a2b3c4d5e"},
                        "note": {"type": "string", "description": "Optionale Notiz zur Lösung"},
                    },
                    "required": ["id"],
                },
            },
            {
                "name": "pflanzen_add_entries",
                "description": (
                    "Ideal für handschriftliche Notizen/Fotos: übernimmt strukturierte "
                    "Einträge in eine Liste. Jeder Eintrag: {raw: handschriftliches Kürzel/"
                    "Original, name: aufgelöster wissenschaftlicher Name ODER code: 6-Buchstaben-/"
                    "EDV-Code, biotoptyp: optional z.B. 'Biotoptyp 1 Wald'}. Nicht aufgelöste "
                    "Einträge werden mit raw+biotoptyp zurückgemeldet, damit du sie mit "
                    "pflanzen_search klären und erneut senden kannst. clear_existing=true "
                    "ersetzt die Liste. Änderungen gelten für alle Nutzer."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "entries": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "raw": {"type": "string", "description": "Original-Kürzel/Notiz, z.B. 'Picea ab.'"},
                                    "name": {"type": "string", "description": "Aufgelöster wissenschaftlicher Name"},
                                    "code": {"type": "string", "description": "Alternativ: 6-Buchstaben- oder EDV-Code"},
                                    "biotoptyp": {"type": "string", "description": "Optional: Biotoptyp, z.B. 'Biotoptyp 1 Wald'"},
                                },
                            },
                        },
                        "clear_existing": {"type": "boolean", "default": False},
                        "list": list_param,
                    },
                    "required": ["entries"],
                },
            },
            {
                "name": "pflanzen_update_list_item",
                "description": (
                    "Ändert einen einzelnen Listeneintrag (Pflanze ersetzen, Biotoptyp oder "
                    "Rohname setzen) oder entfernt ihn. Auswahl per code/edvCode/rawName. "
                    "Mit add=true und identifier wird eine Pflanze zur Liste hinzugefügt."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "list": list_param,
                        "code": {"type": "string", "description": "Bisheriger 6-Buchstaben-Code"},
                        "edvCode": {"type": "string", "description": "Bisheriger EDV-Code"},
                        "rawName": {"type": "string", "description": "Bisheriger Rohname (falls kein Code bekannt)"},
                        "new_code": {"type": "string", "description": "Neue Pflanze (Code, EDV-Code oder Name)"},
                        "biotoptyp": {"type": "string", "description": "Neuer Biotoptyp (leer = entfernen)"},
                        "note": {"type": "string", "description": "Neue Notiz"},
                        "remove": {"type": "boolean", "default": False},
                        "add": {"type": "boolean", "default": False, "description": "true = Pflanze hinzufügen (identifier nötig)"},
                        "identifier": {"type": "string", "description": "Bei add=true: Code/EDV-Code/Name"},
                    },
                },
            },
            {
                "name": "pflanzen_profile_list",
                "description": "Listet gespeicherte Berichts-/Spaltenprofile (z.B. Tirol, Vorarlberg).",
                "annotations": {"readOnlyHint": True},
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "pflanzen_profile_save",
                "description": (
                    "Legt ein Spaltenprofil an/aktualisiert es (z.B. Region Salzburg/Tirol). "
                    "columns = Liste der Kategorie-Schlüssel in gewünschter Reihenfolge; "
                    "labels = optionale Anzeigenamen der Spalten."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "Profilname, z.B. 'Tirol'"},
                        "id": {"type": "string", "description": "Optional: Kurz-ID"},
                        "description": {"type": "string"},
                        "columns": {"type": "array", "items": {"type": "string"}, "description": "Kategorie-Schlüssel, z.B. ['scientificName','germanName','roteListeTirolNord','schutzTirol']"},
                        "labels": {"type": "object", "description": "Optionale Spaltenüberschriften {schlüssel: Label}"},
                        "overwrite": {"type": "boolean", "default": True},
                    },
                    "required": ["name", "columns"],
                },
            },
            {
                "name": "pflanzen_profile_delete",
                "description": "Löscht ein gespeichertes Spaltenprofil.",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {"id": {"type": "string", "description": "Profil-ID oder Name"}},
                    "required": ["id"],
                },
            },
            {
                "name": "pflanzen_export_excel",
                "description": (
                    "Erstellt eine Excel-Datei (.xlsx) aus einer Liste oder Auswahl von Codes. "
                    "Gibt einen Download-Link zurück, den der Nutzer im Browser öffnen kann. "
                    "Wenn Einträge einen Biotoptyp haben, wird pro Biotoptyp ein eigenes "
                    "Tabellenblatt erzeugt. Spalten über profile (z.B. 'tirol', 'vorarlberg') "
                    "oder columns (Kategorie-Schlüssel) wählbar."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": False},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "list": {"type": "string", "description": "Listen-ID (oder weglassen und codes angeben)"},
                        "codes": {"type": "array", "items": {"type": "string"}, "description": "Optional: Auswahl von Codes/EDV-Codes"},
                        "profile": {"type": "string", "description": "Profil-ID oder Name, z.B. 'tirol'"},
                        "columns": {"type": "array", "items": {"type": "string"}, "description": "Alternativ: Spalten-Schlüssel"},
                        "column_labels": {"type": "object", "description": "Optionale Spaltenüberschriften"},
                        "filename": {"type": "string", "description": "Optionaler Dateiname"},
                    },
                },
            },
            {
                "name": "pflanzen_info",
                "description": "Übersicht: Anzahl Pflanzen, benutzerdefinierte Kategorien, Listen und letzte Änderung.",
                "annotations": {"readOnlyHint": True},
                "inputSchema": {"type": "object", "properties": {}},
            },
        ]
    }


class MCPHandler:
    """JSON-RPC-Handler (stdio, zeilenbasiert)."""

    def __init__(self, service: PflanzenService) -> None:
        self.service = service
        self.tool_methods = {
            "pflanzen_search": self.service.tool_search,
            "pflanzen_get": self.service.tool_get,
            "pflanzen_get_list": self.service.tool_get_list,
            "pflanzen_add_names": self.service.tool_add_names,
            "pflanzen_add_codes": self.service.tool_add_codes,
            "pflanzen_add_entries": self.service.tool_add_entries,
            "pflanzen_update_list_item": self.service.tool_update_list_item,
            "pflanzen_profile_list": self.service.tool_profile_list,
            "pflanzen_profile_save": self.service.tool_profile_save,
            "pflanzen_profile_delete": self.service.tool_profile_delete,
            "pflanzen_export_excel": self.service.tool_export_excel,
            "pflanzen_remove_codes": self.service.tool_remove_codes,
            "pflanzen_clear_list": self.service.tool_clear_list,
            "pflanzen_list_create": self.service.tool_list_create,
            "pflanzen_list_list": self.service.tool_list_list,
            "pflanzen_list_delete": self.service.tool_list_delete,
            "pflanzen_add_plants": self.service.tool_add_plants,
            "pflanzen_add_category": self.service.tool_add_category,
            "pflanzen_set_values": self.service.tool_set_values,
            "pflanzen_get_values": self.service.tool_get_values,
            "pflanzen_get_missing_values": self.service.tool_get_missing_values,
            "pflanzen_check_values": self.service.tool_check_values,
            "pflanzen_validate_lists": self.service.tool_validate_lists,
            "pflanzen_report_problem": self.service.tool_report_problem,
            "pflanzen_get_problems": self.service.tool_get_problems,
            "pflanzen_resolve_problem": self.service.tool_resolve_problem,
            "pflanzen_info": self.service.tool_info,
        }

    def handle(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}

        # Notifications (ohne id) brauchen keine Antwort
        if method == "notifications/initialized":
            return None
        if msg_id is None:
            return None

        if method == "initialize":
            if isinstance(params, dict):
                client_version = params.get("protocolVersion")
            else:
                client_version = None
            return self._result(msg_id, {
                "protocolVersion": negotiate_protocol_version(client_version),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "pflanzeninfo", "version": "1.0.0"},
                "instructions": SERVER_INSTRUCTIONS,
            })
        if method == "ping":
            return self._result(msg_id, {})
        if method == "tools/list":
            return self._result(msg_id, list_tools())
        if method == "tools/call":
            if not isinstance(params, dict):
                return self._error(msg_id, -32602, "Ungültige Parameter")
            name = params.get("name")
            args = params.get("arguments") or {}
            if not isinstance(args, dict):
                return self._error(msg_id, -32602, "'arguments' muss ein Objekt sein")
            if name not in self.tool_methods:
                return self._error(msg_id, -32602, f"Unbekanntes Tool: {name}")
            try:
                with self.service.lock:
                    result = self.tool_methods[name](args)
                return self._result(msg_id, {
                    "content": [{
                        "type": "text",
                        "text": json.dumps(result, ensure_ascii=False, separators=(",", ":")),
                    }],
                    # Strukturierte Ausgabe (MCP >= 2025-06-18); ältere Clients
                    # ignorieren das Feld und lesen den Text-Inhalt.
                    "structuredContent": result,
                })
            except ValueError as err:
                return self._result(msg_id, {
                    "isError": True,
                    "content": [{"type": "text", "text": json.dumps(
                        {"error": str(err)}, ensure_ascii=False
                    )}],
                })
            except Exception as err:  # unerwarteter Fehler → als Tool-Fehler melden
                return self._result(msg_id, {
                    "isError": True,
                    "content": [{"type": "text", "text": json.dumps(
                        {"error": f"Interner Fehler: {err}"}, ensure_ascii=False
                    )}],
                })
        return self._error(msg_id, -32601, f"Methode nicht gefunden: {method}")

    def handle_messages(self, payload: Any) -> Optional[Any]:
        """Verarbeitet ein JSON-RPC-Objekt oder Batch (HTTP POST).

        Gibt None zurück, wenn nur Notifications/Responses enthalten waren.
        """
        messages = payload if isinstance(payload, list) else [payload]
        responses: List[Dict[str, Any]] = []
        for message in messages:
            if not isinstance(message, dict):
                responses.append(self._error_dict(None, -32600, "Invalid Request"))
                continue
            try:
                response = self.handle(message)
            except Exception as err:
                print(f"pflanzen_mcp: unerwarteter Fehler: {err}", file=sys.stderr, flush=True)
                msg_id = message.get("id")
                if msg_id is None:
                    continue
                response = self._error(msg_id, -32603, "Internal error")
            if response is not None:
                responses.append(response)
        if not responses:
            return None
        return responses if isinstance(payload, list) else responses[0]

    @staticmethod
    def _error_dict(msg_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": code, "message": message},
        }

    @staticmethod
    def _result(msg_id: Any, result: Any) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _error(msg_id: Any, code: int, message: str) -> Dict[str, Any]:
        return MCPHandler._error_dict(msg_id, code, message)


def resolve_list_file(cli_value: Optional[str]) -> Path:
    if cli_value:
        return Path(cli_value)
    env_value = os.environ.get("PFLANZEN_LIST_FILE")
    if env_value:
        return Path(env_value)
    return DEFAULT_LIST_FILE


def resolve_state_file(cli_value: Optional[str], list_cli: Optional[str]) -> Path:
    if cli_value:
        return Path(cli_value)
    env_value = os.environ.get("PFLANZEN_STATE_FILE")
    if env_value:
        return Path(env_value)
    if list_cli:
        # Tests/isolierte Läufe: gemeinsamer Zustand neben der angegebenen Liste
        return Path(list_cli).parent / "shared_state.json"
    return DEFAULT_STATE_FILE


def resolve_problems_file(cli_value: Optional[str], list_cli: Optional[str]) -> Path:
    if cli_value:
        return Path(cli_value)
    env_value = os.environ.get("PFLANZEN_PROBLEMS_FILE")
    if env_value:
        return Path(env_value)
    if list_cli:
        return Path(list_cli).parent / "problems.json"
    return DEFAULT_PROBLEMS_FILE


def resolve_auth_token(cli_value: Optional[str]) -> Optional[str]:
    if cli_value:
        return cli_value
    env_value = os.environ.get("PFLANZEN_AUTH_TOKEN")
    if env_value:
        return env_value
    return None


def run_stdio(handler: MCPHandler) -> int:
    """MCP über stdio: ein JSON-RPC-Objekt pro Zeile in stdin/stdout."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
            print(json.dumps(response), flush=True)
            continue
        if not isinstance(message, dict):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request"},
            }
            print(json.dumps(response), flush=True)
            continue
        try:
            response = handler.handle(message)
        except Exception as err:
            print(f"pflanzen_mcp: unerwarteter Fehler: {err}", file=sys.stderr, flush=True)
            msg_id = message.get("id")
            if msg_id is None:
                continue
            response = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32603, "message": "Internal error"},
            }
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


# ---------------------------------------------------------------------------
# Transport 2: Streamable HTTP (MCP 2025-03-26 / 2025-06-18 / 2025-11-25)
#
# Ein einzelner Endpunkt (Standard /mcp), zustandslos:
#   POST  -> JSON-RPC-Nachricht, Antwort als application/json
#            (Notifications/Responses: 202 Accepted ohne Inhalt)
#   GET   -> 405 (kein Server-Push/SSE-Stream nötig)
#   DELETE-> 405 (keine Sessions)
# ---------------------------------------------------------------------------

class MCPHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        handler_cls: type,
        *,
        mcp_handler: MCPHandler,
        path: str,
        auth_token: Optional[str],
        allowed_origins: List[str],
        tls_context: Optional[ssl.SSLContext] = None,
        static_dir: Optional[Path] = None,
        state_file: Optional[Path] = None,
        list_file: Optional[Path] = None,
        problems_file: Optional[Path] = None,
    ) -> None:
        self.mcp_handler = mcp_handler
        self.mcp_path = path
        self.auth_token = auth_token
        self.allowed_origins = [o.rstrip("/").lower() for o in allowed_origins]
        self.tls_context = tls_context
        self.static_dir = static_dir
        self.state_file = state_file
        self.list_file = list_file
        self.problems_file = problems_file
        super().__init__(server_address, handler_cls)

    def get_request(self):
        sock, addr = super().get_request()
        if self.tls_context is not None:
            try:
                sock = self.tls_context.wrap_socket(sock, server_side=True)
            except OSError:
                try:
                    sock.close()
                except OSError:
                    pass
                raise
        return sock, addr


class MCPHttpRequestHandler(BaseHTTPRequestHandler):
    """HTTP-Schicht für den Streamable-HTTP-Transport (nur Standardbibliothek)."""

    protocol_version = "HTTP/1.1"
    server_version = "pflanzeninfo-mcp/1.0"

    # --- Hilfsfunktionen ---------------------------------------------------

    @property
    def mcp_server(self) -> MCPHttpServer:
        return self.server  # type: ignore[return-value]

    def _request_path(self) -> str:
        path = urlsplit(self.path).path or "/"
        if len(path) > 1:
            path = path.rstrip("/")
        return path

    @staticmethod
    def _rpc_error_payload(code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": code, "message": message}}

    def _send_payload(
        self,
        status: int,
        payload: Any = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        if payload is None:
            body = b""
        elif isinstance(payload, (bytes, bytearray)):
            body = bytes(payload)
        else:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        if payload is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _send_rpc_error(
        self,
        status: int,
        code: int,
        message: str,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self._send_payload(status, self._rpc_error_payload(code, message), extra_headers)

    # --- Zugriffsprüfungen -------------------------------------------------

    def _check_auth(self) -> bool:
        expected = self.mcp_server.auth_token
        if not expected:
            return True
        value = self.headers.get("Authorization") or ""
        scheme, _, provided = value.partition(" ")
        if scheme.lower() == "bearer":
            provided = provided.strip()
            if provided and hmac.compare_digest(
                provided.encode("utf-8"), expected.encode("utf-8")
            ):
                return True
        self._send_rpc_error(
            HTTPStatus.UNAUTHORIZED, -32001, "Unauthorized",
            {"WWW-Authenticate": 'Bearer realm="pflanzeninfo-mcp"'},
        )
        return False

    def _check_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            # Nicht-Browser-Clients (curl, SDK, ChatGPT-Backend) senden kein Origin.
            return True
        if "*" in self.mcp_server.allowed_origins:
            return True
        try:
            parsed = urlsplit(origin)
            host = (parsed.hostname or "").lower()
        except ValueError:
            parsed = None
            host = ""
        if parsed is not None and parsed.scheme in ("http", "https") and host:
            # Schutz vor DNS-Rebinding: lokale Origins sind immer erlaubt.
            if host in LOCAL_ORIGIN_HOSTS:
                return True
            normalized = f"{parsed.scheme}://{parsed.netloc}".lower().rstrip("/")
            if normalized in self.mcp_server.allowed_origins:
                return True
        self._send_rpc_error(
            HTTPStatus.FORBIDDEN, -32003,
            "Origin nicht erlaubt. Mit --allow-origin <origin> freigeben.",
        )
        return False

    def _check_common(self) -> bool:
        """Auth, Origin und Pfad prüfen; bei Fehler wird bereits geantwortet."""
        if not self._check_auth():
            return False
        if not self._check_origin():
            return False
        if self._request_path() != self.mcp_server.mcp_path:
            self._send_rpc_error(HTTPStatus.NOT_FOUND, -32004, "Not Found")
            return False
        return True

    # --- HTTP-Methoden -----------------------------------------------------

    def _handle_unsupported_method(self) -> None:
        if not self._check_common():
            return
        self._send_rpc_error(
            HTTPStatus.METHOD_NOT_ALLOWED, -32005,
            "Methode nicht erlaubt (nur POST).",
            {"Allow": "POST"},
        )

    # --- Statische Web-App (index.html, js/, css/, data/) ------------------

    _STATIC_TYPES = {
        ".html": "text/html; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".png": "image/png",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".txt": "text/plain; charset=utf-8",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
    _STATIC_ALLOWED_FILES = {"index.html", "favicon.svg", "data/flora_austriaca_full.json", "data/plants_index.json"}

    def _send_bytes(self, status: int, body: bytes, content_type: str,
                    cache: str = "no-cache", head_only: bool = False,
                    extra_headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        if status != HTTPStatus.NOT_MODIFIED:
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if status != HTTPStatus.NOT_MODIFIED and not head_only and body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _maybe_gzip_body(self, body: bytes, content_type: str) -> tuple[bytes, Dict[str, str]]:
        """Komprimiert dynamische Antworten (z.B. shared_state.json) bei Bedarf."""
        extra = {"Vary": "Accept-Encoding"}
        accept_encoding = (self.headers.get("Accept-Encoding") or "").lower()
        compressible = content_type.startswith(
            ("application/json", "text/", "application/javascript", "image/svg"))
        if "gzip" in accept_encoding and compressible and len(body) > 0:
            extra["Content-Encoding"] = "gzip"
            return gzip.compress(body, compresslevel=6), extra
        return body, extra

    def _serve_static(self, head_only: bool = False) -> None:
        static_dir = self.mcp_server.static_dir
        if static_dir is None:
            self._send_rpc_error(HTTPStatus.METHOD_NOT_ALLOWED, -32005,
                                 "Methode nicht erlaubt (nur POST).", {"Allow": "POST"})
            return
        raw_path = urlsplit(self.path).path or "/"
        try:
            rel = unquote(raw_path)
        except Exception:
            self._send_bytes(HTTPStatus.BAD_REQUEST, b"Bad Request", "text/plain; charset=utf-8", head_only=head_only)
            return
        if "\x00" in rel or "\\" in rel or ".." in rel.split("/"):
            self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8", head_only=head_only)
            return
        rel = rel.lstrip("/")
        if rel == "":
            rel = "index.html"

        # Dynamische gemeinsame Dateien
        if rel == "data/shared_state.json":
            state_file = self.mcp_server.state_file
            etag = None
            if state_file is not None and state_file.is_file():
                try:
                    st = state_file.stat()
                    etag = '"' + format(st.st_mtime_ns, "x") + "-" + format(st.st_size, "x") + '"'
                    body = state_file.read_bytes()
                except OSError:
                    body = b"{}"
            else:
                body = json.dumps(SharedStore.empty_state(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
            if etag and (self.headers.get("If-None-Match") or "").strip() == etag:
                self._send_bytes(HTTPStatus.NOT_MODIFIED, b"", "", cache="no-cache",
                                 head_only=head_only, extra_headers={"ETag": etag, "Vary": "Accept-Encoding"})
                return
            body, extra = self._maybe_gzip_body(body, ctype)
            if etag:
                extra["ETag"] = etag
            self._send_bytes(HTTPStatus.OK, body, ctype,
                             cache="no-cache", head_only=head_only, extra_headers=extra)
            return
        if rel == "data/ki_liste.json":
            list_file = self.mcp_server.list_file
            if list_file is None or not list_file.is_file():
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8", head_only=head_only)
                return
            try:
                st = list_file.stat()
                etag = '"' + format(st.st_mtime_ns, "x") + "-" + format(st.st_size, "x") + '"'
                body = list_file.read_bytes()
            except OSError:
                self._send_bytes(HTTPStatus.INTERNAL_SERVER_ERROR, b"Error", "text/plain; charset=utf-8", head_only=head_only)
                return
            ctype = "application/json; charset=utf-8"
            if (self.headers.get("If-None-Match") or "").strip() == etag:
                self._send_bytes(HTTPStatus.NOT_MODIFIED, b"", "", cache="no-cache",
                                 head_only=head_only, extra_headers={"ETag": etag, "Vary": "Accept-Encoding"})
                return
            body, extra = self._maybe_gzip_body(body, ctype)
            extra["ETag"] = etag
            self._send_bytes(HTTPStatus.OK, body, ctype,
                             cache="no-cache", head_only=head_only, extra_headers=extra)
            return

        if rel.startswith("exports/"):
            name = rel[len("exports/"):]
            if not name or "/" in name or "\\" in name or ".." in name:
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8", head_only=head_only)
                return
            state_file = self.mcp_server.state_file or DEFAULT_STATE_FILE
            target = state_file.parent / "exports" / name
            if not target.is_file():
                self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8", head_only=head_only)
                return
            try:
                body = target.read_bytes()
            except OSError:
                self._send_bytes(HTTPStatus.INTERNAL_SERVER_ERROR, b"Error", "text/plain; charset=utf-8", head_only=head_only)
                return
            self._send_bytes(HTTPStatus.OK, body, self._STATIC_TYPES[".xlsx"], cache="no-store",
                             head_only=head_only,
                             extra_headers={"Content-Disposition": f'attachment; filename="{name}"'})
            return
        if rel == "favicon.ico":
            self._send_bytes(HTTPStatus.NO_CONTENT, b"", "image/x-icon", head_only=head_only)
            return
        allowed = rel in self._STATIC_ALLOWED_FILES or rel.startswith("css/") or rel.startswith("js/")
        if not allowed:
            self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8", head_only=head_only)
            return
        target = (static_dir / rel).resolve()
        try:
            target.relative_to(static_dir.resolve())
        except ValueError:
            self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8", head_only=head_only)
            return
        if not target.is_file():
            self._send_bytes(HTTPStatus.NOT_FOUND, b"Not Found", "text/plain; charset=utf-8", head_only=head_only)
            return
        try:
            st = target.stat()
        except OSError:
            self._send_bytes(HTTPStatus.INTERNAL_SERVER_ERROR, b"Error", "text/plain; charset=utf-8", head_only=head_only)
            return
        etag = '"' + format(st.st_mtime_ns, "x") + "-" + format(st.st_size, "x") + '"'
        extra = {"ETag": etag, "Vary": "Accept-Encoding"}
        if rel == "index.html":
            cache_policy = "no-cache"
        elif rel in ("data/flora_austriaca_full.json", "data/plants_index.json"):
            cache_policy = "public, max-age=86400, stale-while-revalidate=604800"
        elif rel.startswith(("js/", "css/")) or rel == "favicon.svg":
            cache_policy = "public, max-age=3600, stale-while-revalidate=86400"
        else:
            cache_policy = "no-cache"
        if (self.headers.get("If-None-Match") or "").strip() == etag:
            self._send_bytes(HTTPStatus.NOT_MODIFIED, b"", "", cache=cache_policy,
                             head_only=head_only, extra_headers=extra)
            return
        ctype = self._STATIC_TYPES.get(target.suffix.lower(), "application/octet-stream")
        accept_encoding = (self.headers.get("Accept-Encoding") or "").lower()
        compressible = target.suffix.lower() in (".json", ".js", ".css", ".html", ".svg", ".txt")
        body: Optional[bytes] = None
        if "gzip" in accept_encoding and compressible and st.st_size > 1024:
            gz_path = target.with_name(target.name + ".gz")
            try:
                if not gz_path.is_file() or gz_path.stat().st_mtime_ns < st.st_mtime_ns:
                    compressed = gzip.compress(target.read_bytes(), compresslevel=6)
                    tmp = gz_path.with_name(gz_path.name + "." + str(os.getpid()) + ".tmp")
                    tmp.write_bytes(compressed)
                    os.replace(tmp, gz_path)
                body = gz_path.read_bytes()
                extra["Content-Encoding"] = "gzip"
            except OSError:
                body = None
        if body is None:
            try:
                body = target.read_bytes()
            except OSError:
                self._send_bytes(HTTPStatus.INTERNAL_SERVER_ERROR, b"Error", "text/plain; charset=utf-8", head_only=head_only)
                return
        self._send_bytes(HTTPStatus.OK, body, ctype, cache=cache_policy,
                         head_only=head_only, extra_headers=extra)

    def _send_download(self, body: bytes, filename: str) -> None:
        safe = re.sub(r'[^A-Za-z0-9._-]+', '_', filename or "export.xlsx")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", self._STATIC_TYPES[".xlsx"])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Disposition", f'attachment; filename="{safe}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle_get_list(self, list_id: str) -> None:
        try:
            result = self.mcp_server.mcp_handler.service.tool_get_list({"list": list_id})
        except ValueError as err:
            self._send_payload(HTTPStatus.NOT_FOUND, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Liste lesen fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        self._send_payload(HTTPStatus.OK, {"ok": True, **result}, {"Cache-Control": "no-store"})

    def _handle_get_profiles(self) -> None:
        try:
            result = self.mcp_server.mcp_handler.service.tool_profile_list({})
        except Exception:
            result = {"count": 0, "profiles": []}
        self._send_payload(HTTPStatus.OK, {"ok": True, **result}, {"Cache-Control": "no-store"})

    def _handle_profile_save(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        try:
            result = self.mcp_server.mcp_handler.service.tool_profile_save(payload)
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Profil speichern fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        self._send_payload(HTTPStatus.OK, {"ok": True, **result})

    def _handle_profile_delete(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        try:
            result = self.mcp_server.mcp_handler.service.tool_profile_delete(payload)
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        self._send_payload(HTTPStatus.OK, {"ok": True, **result})

    def _handle_update_list_item(self, list_id: str) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        payload = dict(payload)
        payload["list"] = list_id
        try:
            result = self.mcp_server.mcp_handler.service.tool_update_list_item(payload)
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Listeneintrag ändern fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        self._send_payload(HTTPStatus.OK, {"ok": True, **result})

    def _handle_export_get(self) -> None:
        query = parse_qs(urlsplit(self.path).query)
        def one(key):
            vals = query.get(key)
            return vals[0] if vals else None
        list_id = one("list")
        profile = one("profile")
        columns = [c for c in (one("columns") or "").split(",") if c.strip()] or None
        codes = [c for c in (one("codes") or "").split(",") if c.strip()] or None
        filename = one("filename")
        try:
            data, sheet_info, _labels, _cols = self.mcp_server.mcp_handler.service.build_export_workbook(
                list_id=list_id, codes=codes, profile=profile, columns=columns,
            )
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Excel-Export fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        name = filename or ("pflanzen_export_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".xlsx")
        if not name.lower().endswith(".xlsx"):
            name += ".xlsx"
        self._send_download(data, name)

    def _handle_export_post(self) -> None:
        payload = self._read_json_body(max_bytes=2_000_000)
        if payload is None:
            return
        try:
            data, sheet_info, _labels, _cols = self.mcp_server.mcp_handler.service.build_export_workbook(
                list_id=payload.get("list"),
                codes=payload.get("codes"),
                profile=payload.get("profile"),
                columns=payload.get("columns"),
                column_labels=payload.get("column_labels"),
            )
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Excel-Export fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        name = payload.get("filename") or ("pflanzen_export_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".xlsx")
        if not str(name).lower().endswith(".xlsx"):
            name = str(name) + ".xlsx"
        self._send_download(data, str(name))

    def _handle_get_problems(self) -> None:
        """GET /api/problems?status=open|resolved|all – Problemmeldungen lesen."""
        query = parse_qs(urlsplit(self.path).query)
        status = (query.get("status") or ["open"])[0]
        problems_file = self.mcp_server.problems_file or DEFAULT_PROBLEMS_FILE
        try:
            data = ProblemsStore(problems_file).load()
        except Exception:
            data = {"updatedAt": None, "problems": []}
        problems = [p for p in data.get("problems", []) if isinstance(p, dict)]
        if status and status != "all":
            problems = [p for p in problems if p.get("status", "open") == status]
        self._send_payload(HTTPStatus.OK, {
            "count": len(problems), "updatedAt": data.get("updatedAt"), "problems": problems,
        }, {"Cache-Control": "no-store"})

    def do_GET(self) -> None:  # noqa: N802
        path = self._request_path()
        if path == self.mcp_server.mcp_path:
            self._handle_unsupported_method()
            return
        if path == "/api/problems":
            self._handle_get_problems()
            return
        if path == "/api/profiles":
            self._handle_get_profiles()
            return
        if path == "/api/export":
            self._handle_export_get()
            return
        if path == "/api/lists":
            try:
                data = self.mcp_server.mcp_handler.service.tool_list_list({})
            except Exception:
                data = {"count": 0, "lists": []}
            self._send_payload(HTTPStatus.OK, {"ok": True, **data}, {"Cache-Control": "no-store"})
            return
        if path.startswith("/api/lists/") and len(path) > len("/api/lists/"):
            self._handle_get_list(unquote(path[len("/api/lists/"):]))
            return
        self._serve_static(head_only=False)

    def do_HEAD(self) -> None:  # noqa: N802
        if self._request_path() == self.mcp_server.mcp_path:
            self._handle_unsupported_method()
            return
        self._serve_static(head_only=True)

    do_DELETE = _handle_unsupported_method
    do_OPTIONS = _handle_unsupported_method
    do_PUT = _handle_unsupported_method
    do_PATCH = _handle_unsupported_method

    def _read_json_body(self, max_bytes: int = 200_000) -> Optional[Dict[str, Any]]:
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type and content_type != "application/json":
            self._send_payload(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"ok": False, "error": "Content-Type muss application/json sein."})
            return None
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Ungültiger Content-Length."})
            return None
        if length <= 0 or length > max_bytes:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Ungültiger Request-Body."})
            return None
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Parse error"})
            return None
        if not isinstance(payload, dict):
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "JSON-Objekt erwartet."})
            return None
        return payload

    def _handle_set_value(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        service = self.mcp_server.mcp_handler.service
        category = payload.get("category")
        plant = payload.get("plant") if isinstance(payload.get("plant"), dict) else {}
        identifier = (payload.get("identifier") or plant.get("edvCode") or plant.get("code")
                      or payload.get("edvCode") or payload.get("code"))
        if not isinstance(category, str) or not category.strip():
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "'category' fehlt."})
            return
        if not isinstance(identifier, str) or not identifier.strip():
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "Pflanze/Bezeichner fehlt."})
            return
        try:
            if payload.get("remove") is True:
                result = service.tool_delete_value({"category": category, "identifier": identifier})
                self._send_payload(HTTPStatus.OK, {"ok": True, **result})
                return
            entry: Dict[str, Any] = {"identifier": identifier, "value": payload.get("value")}
            for field in ("url", "source", "page", "note", "citation", "evidence"):
                if payload.get(field) is not None:
                    entry[field] = payload.get(field)
            result = service.tool_set_values({"category": category, "values": [entry]})
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Wert speichern fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        self._send_payload(HTTPStatus.OK, {"ok": True, **result})

    def _handle_add_plants(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        try:
            result = self.mcp_server.mcp_handler.service.tool_add_plants(payload)
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Pflanze hinzufügen fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        self._send_payload(HTTPStatus.CREATED, {"ok": True, **result})

    def _handle_save_list(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        try:
            result = self.mcp_server.mcp_handler.service.tool_save_list(payload)
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        except Exception as err:
            print(f"pflanzen_mcp: Liste speichern fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_payload(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": "Interner Fehler."})
            return
        self._send_payload(HTTPStatus.CREATED if result.get("status") == "created" else HTTPStatus.OK,
                           {"ok": True, **result})

    def _handle_delete_list(self) -> None:
        payload = self._read_json_body()
        if payload is None:
            return
        try:
            result = self.mcp_server.mcp_handler.service.tool_list_delete(payload)
        except ValueError as err:
            self._send_payload(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(err)})
            return
        self._send_payload(HTTPStatus.OK, {"ok": True, **result})

    def _handle_report_problem(self) -> None:
        """POST /api/problems – Problemmeldung aus dem Web-Formular speichern."""
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type and content_type != "application/json":
            self._send_rpc_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, -32600,
                                 "Content-Type muss application/json sein.")
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32600, "Ungültiger Content-Length.")
            return
        if length <= 0 or length > 100_000:
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32600, "Ungültiger Request-Body.")
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32700, "Parse error")
            return
        if not isinstance(payload, dict):
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32600, "JSON-Objekt erwartet.")
            return
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32602, "'text' darf nicht leer sein.")
            return
        text = text.strip()
        if len(text) > 5000:
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32602, "'text' ist zu lang (max. 5000 Zeichen).")
            return
        page = payload.get("page") or ""
        if not isinstance(page, str):
            page = str(page)
        page = page.strip()[:1000]
        kind = payload.get("kind") or "problem"
        if kind not in ("problem", "feature"):
            kind = "problem"
        problems_file = self.mcp_server.problems_file or DEFAULT_PROBLEMS_FILE
        try:
            problem = ProblemsStore(problems_file).add(text, page, kind=kind, source="web")
        except Exception as err:
            print(f"pflanzen_mcp: Problemmeldung fehlgeschlagen: {err}", file=sys.stderr, flush=True)
            self._send_rpc_error(HTTPStatus.INTERNAL_SERVER_ERROR, -32603, "Speichern fehlgeschlagen.")
            return
        self._send_payload(HTTPStatus.CREATED, {"ok": True, "id": problem["id"], "problem": problem})

    def do_POST(self) -> None:  # noqa: N802 (http.server-Namensschema)
        if self._request_path() == "/api/problems":
            self._handle_report_problem()
            return
        if self._request_path() == "/api/values":
            self._handle_set_value()
            return
        if self._request_path() == "/api/plants":
            self._handle_add_plants()
            return
        if self._request_path() == "/api/lists":
            self._handle_save_list()
            return
        if self._request_path() == "/api/lists/delete":
            self._handle_delete_list()
            return
        if self._request_path() == "/api/profiles":
            self._handle_profile_save()
            return
        if self._request_path() == "/api/profiles/delete":
            self._handle_profile_delete()
            return
        if self._request_path() == "/api/export":
            self._handle_export_post()
            return
        if self._request_path().startswith("/api/lists/") and self._request_path().endswith("/items"):
            list_id = unquote(self._request_path()[len("/api/lists/"):-len("/items")])
            if list_id:
                self._handle_update_list_item(list_id)
                return
        if not self._check_common():
            return

        # Content-Type prüfen (leer wird toleriert, falsch nicht)
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type and content_type != "application/json":
            self._send_rpc_error(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE, -32600,
                "Content-Type muss application/json sein.",
            )
            return

        # Accept prüfen: Client muss JSON oder SSE akzeptieren
        accept = self.headers.get("Accept")
        if accept:
            media = [a.split(";")[0].strip().lower() for a in accept.split(",")]
            if not any(m in ("application/json", "text/event-stream", "*/*", "application/*") for m in media):
                self._send_rpc_error(
                    HTTPStatus.NOT_ACCEPTABLE, -32600,
                    "Accept muss application/json oder text/event-stream enthalten.",
                )
                return

        # Protokollversion (ab 2025-06-18 als Header)
        protocol_header = self.headers.get("MCP-Protocol-Version")
        if protocol_header and protocol_header not in SUPPORTED_PROTOCOL_VERSIONS:
            self._send_rpc_error(
                HTTPStatus.BAD_REQUEST, -32600,
                f"Nicht unterstützte MCP-Protokollversion: {protocol_header}",
            )
            return

        length_header = self.headers.get("Content-Length")
        if length_header is None:
            self._send_rpc_error(
                HTTPStatus.LENGTH_REQUIRED, -32600, "Content-Length erforderlich.",
            )
            return
        try:
            length = int(length_header)
        except ValueError:
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32600, "Ungültiger Content-Length.")
            return
        if length <= 0:
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32700, "Leerer Request-Body.")
            return
        if length > MAX_HTTP_BODY_BYTES:
            self._send_rpc_error(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, -32600,
                f"Request-Body zu groß (max. {MAX_HTTP_BODY_BYTES} Bytes).",
            )
            return

        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32700, "Parse error")
            return

        if isinstance(payload, list) and not payload:
            self._send_rpc_error(HTTPStatus.BAD_REQUEST, -32600, "Invalid Request")
            return

        try:
            response = self.mcp_server.mcp_handler.handle_messages(payload)
        except Exception as err:  # unerwarteter Fehler → kein Stacktrace nach außen
            print(f"pflanzen_mcp: unerwarteter Fehler: {err}", file=sys.stderr, flush=True)
            self._send_rpc_error(HTTPStatus.INTERNAL_SERVER_ERROR, -32603, "Internal error")
            return

        if response is None:
            # Nur Notifications/Responses erhalten → 202 Accepted
            self._send_payload(HTTPStatus.ACCEPTED)
            return
        self._send_payload(HTTPStatus.OK, response)


def create_tls_context(cert_file: Optional[str], key_file: Optional[str]) -> Optional[ssl.SSLContext]:
    if not cert_file and not key_file:
        return None
    if not cert_file or not key_file:
        raise ValueError("--tls-cert und --tls-key müssen gemeinsam angegeben werden.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile=cert_file, keyfile=key_file)
    return context


def run_http(
    handler: MCPHandler,
    *,
    host: str = DEFAULT_HTTP_HOST,
    port: int = DEFAULT_HTTP_PORT,
    path: str = DEFAULT_HTTP_PATH,
    auth_token: Optional[str] = None,
    allowed_origins: Optional[List[str]] = None,
    tls_cert: Optional[str] = None,
    tls_key: Optional[str] = None,
    static_dir: Optional[Path] = None,
    state_file: Optional[Path] = None,
    list_file: Optional[Path] = None,
    problems_file: Optional[Path] = None,
) -> int:
    """Startet den Streamable-HTTP-Server (blockiert bis Strg+C)."""
    normalized_path = "/" + path.strip("/")
    if normalized_path != "/":
        normalized_path = normalized_path.rstrip("/")
    tls_context = create_tls_context(tls_cert, tls_key)
    server = MCPHttpServer(
        (host, port),
        MCPHttpRequestHandler,
        mcp_handler=handler,
        path=normalized_path,
        auth_token=auth_token,
        allowed_origins=list(allowed_origins or []),
        tls_context=tls_context,
        static_dir=static_dir,
        state_file=state_file,
        list_file=list_file,
        problems_file=problems_file,
    )
    scheme = "https" if tls_context else "http"
    shown_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    print(
        f"pflanzen_mcp: Streamable-HTTP MCP-Server auf {scheme}://{shown_host}:{port}{normalized_path}",
        file=sys.stderr, flush=True,
    )
    if auth_token:
        print("pflanzen_mcp: Bearer-Token erforderlich (PFLANZEN_AUTH_TOKEN / --auth-token).",
              file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("pflanzen_mcp: beendet.", file=sys.stderr, flush=True)
    finally:
        server.server_close()
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="PflanzenInfo MCP-Server (stdio oder Streamable HTTP)"
    )
    parser.add_argument("--data-file", default=str(DEFAULT_DATA_FILE))
    parser.add_argument("--list-file", default=None)
    parser.add_argument(
        "--state-file", default=None,
        help="Gemeinsamer Zustand (Pflanzen/Kategorien/Werte/Listen; Standard: data/shared_state.json)",
    )
    parser.add_argument(
        "--problems-file", default=None,
        help="Gemeldete Probleme aus dem Web-Formular (Standard: data/problems.json)",
    )
    parser.add_argument(
        "--http", action="store_true",
        help="Streamable-HTTP-Transport statt stdio starten",
    )
    parser.add_argument("--host", default=DEFAULT_HTTP_HOST, help="HTTP-Bind-Adresse (Standard: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT, help="HTTP-Port (Standard: 8766)")
    parser.add_argument("--path", default=DEFAULT_HTTP_PATH, help="MCP-Endpunkt (Standard: /mcp)")
    parser.add_argument(
        "--auth-token", default=None,
        help="Bearer-Token für HTTP (besser per Umgebungsvariable PFLANZEN_AUTH_TOKEN)",
    )
    parser.add_argument(
        "--allow-origin", action="append", default=[],
        help="Zusätzlich erlaubter Origin-Header (mehrfach angebbar; '*' deaktiviert Prüfung)",
    )
    parser.add_argument("--tls-cert", default=None, help="TLS-Zertifikat (PEM) für HTTPS")
    parser.add_argument("--tls-key", default=None, help="TLS-Schlüssel (PEM) für HTTPS")
    parser.add_argument(
        "--static-dir", default=str(BASE_DIR),
        help="Ordner mit index.html/js/css/data für die Web-App im HTTP-Modus (Standard: Projektordner)",
    )
    parser.add_argument(
        "--no-static", action="store_true",
        help="Keine statische Web-App über den HTTP-Server ausliefern",
    )
    parser.add_argument(
        "--public-url", default=None,
        help="Öffentliche Basis-URL (z.B. Tunnel/Server) für Download-Links aus MCP-Tools "
             "(besser per Umgebungsvariable PFLANZEN_PUBLIC_URL)",
    )
    parsed = parser.parse_args(argv)

    if bool(parsed.tls_cert) != bool(parsed.tls_key):
        parser.error("--tls-cert und --tls-key müssen gemeinsam angegeben werden.")
    if not (1 <= parsed.port <= 65535):
        parser.error("--port muss zwischen 1 und 65535 liegen.")

    list_file = resolve_list_file(parsed.list_file)
    state_file = resolve_state_file(parsed.state_file, parsed.list_file)
    problems_file = resolve_problems_file(parsed.problems_file, parsed.list_file)
    service = PflanzenService(
        data_file=Path(parsed.data_file),
        list_file=list_file,
        state_file=state_file,
        problems_file=problems_file,
        public_url=parsed.public_url,
    )
    handler = MCPHandler(service)

    if parsed.http:
        try:
            return run_http(
                handler,
                host=parsed.host,
                port=parsed.port,
                path=parsed.path,
                auth_token=resolve_auth_token(parsed.auth_token),
                allowed_origins=parsed.allow_origin,
                tls_cert=parsed.tls_cert,
                tls_key=parsed.tls_key,
                static_dir=None if parsed.no_static else Path(parsed.static_dir),
                state_file=state_file,
                list_file=list_file,
                problems_file=problems_file,
            )
        except (OSError, ValueError) as err:
            print(f"pflanzen_mcp: HTTP-Server konnte nicht starten: {err}", file=sys.stderr, flush=True)
            return 1
    return run_stdio(handler)


if __name__ == "__main__":
    sys.exit(main())
