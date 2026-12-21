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
    --list-file <pfad>   KI-Liste (Standard: data/ki_liste.json,
                         oder Umgebungsvariable PFLANZEN_LIST_FILE)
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
import difflib
import hmac
import json
import os
import re
import ssl
import sys
import tempfile
import threading
import unicodedata
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_FILE = BASE_DIR / "data" / "flora_austriaca_full.json"
DEFAULT_LIST_FILE = BASE_DIR / "data" / "ki_liste.json"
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
MAX_LIST_ENTRIES = 1000
MAX_NAME_LENGTH = 200
MAX_CANDIDATES = 5
DEFAULT_HTTP_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = 8766
DEFAULT_HTTP_PATH = "/mcp"
MAX_HTTP_BODY_BYTES = 1_000_000
LOCAL_ORIGIN_HOSTS = ("localhost", "127.0.0.1", "::1")

SERVER_INSTRUCTIONS = (
    "PflanzenInfo: Pflanzen aus handschriftlichen Notizen oder Textlisten in "
    "die KI-Liste der PflanzenInfo-App eintragen. Workflow: (1) Namen mit "
    "pflanzen_add_names übergeben (clear_existing=true ersetzt die Liste). "
    "(2) Bei 'ambiguous' beim Nutzer nachfragen und die gewählte Pflanze mit "
    "pflanzen_add_codes (Code oder EDV-Code) eindeutig eintragen; bei "
    "'not_found' mit pflanzen_search suchen oder den Namen erfragen. "
    "(3) Nicht raten. Die Liste wird in der App über '🤖 KI-Liste laden' "
    "angezeigt."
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
    "bernerKonvention", "citesAnhang", "ell_L", "ell_T", "ell_K", "ell_F",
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


class PlantDatabase:
    """Lädt flora_austriaca_full.json einmal und stellt Suche/Auflösung bereit."""

    def __init__(self, data_file: Path) -> None:
        if not data_file.is_file():
            raise FileNotFoundError(f"Pflanzendatenbank nicht gefunden: {data_file}")
        with data_file.open("r", encoding="utf-8") as fh:
            plants = json.load(fh)
        if not isinstance(plants, list):
            raise ValueError("Pflanzendatenbank hat ungültiges Format (Liste erwartet).")
        self.plants: List[Dict[str, Any]] = [p for p in plants if isinstance(p, dict)]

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

    def save(self, items: List[Dict[str, Any]]) -> str:
        updated_at = now_iso()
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

    def __init__(self, data_file: Path, list_file: Path) -> None:
        self.data_file = data_file
        self.list_file = list_file
        self._db: Optional[PlantDatabase] = None
        self.store = ListStore(list_file)
        # Schützt Datenbank-Lazy-Loading und Datei-Schreibzugriffe bei
        # parallelen Anfragen (ThreadingHTTPServer).
        self.lock = threading.RLock()

    @property
    def db(self) -> PlantDatabase:
        # Datenbank erst beim ersten Tool-Aufruf laden (initialize bleibt schnell)
        with self.lock:
            if self._db is None:
                self._db = PlantDatabase(self.data_file)
            return self._db

    @staticmethod
    def _item_key(item: Dict[str, Any]) -> str:
        return str(item.get("edvCode") or item.get("code") or "").lower()

    @staticmethod
    def _list_item(plant: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "code": plant.get("code", ""),
            "scientificName": plant.get("scientificName", ""),
            "edvCode": str(plant.get("edvCode", "") or ""),
            "germanName": plant.get("germanName", ""),
            "addedAt": now_iso(),
        }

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
        detail = {"found": True}
        for field in DETAIL_FIELDS:
            value = plant.get(field)
            if value not in (None, ""):
                detail[field] = value
        detail["edvCode"] = str(plant.get("edvCode", "") or "")
        return detail

    def tool_get_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        data = self.store.load()
        return {
            "count": len(data["items"]),
            "updatedAt": data["updatedAt"],
            "items": data["items"],
        }

    def _add_plants(
        self,
        plants: List[Dict[str, Any]],
        clear_existing: bool,
    ) -> Dict[str, Any]:
        current = [] if clear_existing else self.store.load()["items"]
        items = list(current)
        existing_keys = {self._item_key(it) for it in items}
        added: List[Dict[str, Any]] = []
        already_present: List[str] = []
        for plant in plants:
            key = self._item_key(self._list_item(plant))
            if key in existing_keys:
                already_present.append(str(plant.get("code", "")))
                continue
            if len(items) >= MAX_LIST_ENTRIES:
                raise ValueError(
                    f"KI-Liste ist voll (max. {MAX_LIST_ENTRIES} Einträge)."
                )
            item = self._list_item(plant)
            items.append(item)
            existing_keys.add(key)
            added.append(item)
        updated_at = self.store.save(items)
        return {
            "added": added,
            "already_present": already_present,
            "count": len(items),
            "updatedAt": updated_at,
        }

    def tool_add_names(self, args: Dict[str, Any]) -> Dict[str, Any]:
        names = validate_string_list(args.get("names"), "names", max_items=500)
        clear_existing = bool(args.get("clear_existing", False))
        matched_plants: List[Dict[str, Any]] = []
        ambiguous: List[Dict[str, Any]] = []
        not_found: List[str] = []
        for raw_name in names:
            result = self.db.resolve_name(raw_name)
            if result["status"] == "matched":
                plant = self.db.find_by_identifier(str(result.get("edvCode") or "")) \
                    or self.db.find_by_identifier(str(result.get("code") or ""))
                if plant:
                    matched_plants.append(plant)
            elif result["status"] == "ambiguous":
                ambiguous.append({
                    "input": raw_name,
                    "candidates": result.get("candidates", []),
                })
            else:
                not_found.append(raw_name)

        # Mehrfach genannte gleiche Pflanzen nur einmal übernehmen
        deduped: List[Dict[str, Any]] = []
        seen = set()
        for plant in matched_plants:
            key = self._item_key(self._list_item(plant))
            if key not in seen:
                seen.add(key)
                deduped.append(plant)

        result = self._add_plants(deduped, clear_existing)
        result["ambiguous"] = ambiguous
        result["not_found"] = not_found
        return result

    def tool_add_codes(self, args: Dict[str, Any]) -> Dict[str, Any]:
        codes = validate_string_list(args.get("codes"), "codes", max_items=500)
        clear_existing = bool(args.get("clear_existing", False))
        plants: List[Dict[str, Any]] = []
        invalid: List[str] = []
        for code in codes:
            plant = self.db.find_by_identifier(code)
            if plant:
                plants.append(plant)
            else:
                invalid.append(code)
        result = self._add_plants(plants, clear_existing)
        result["invalid_codes"] = invalid
        return result

    def tool_remove_codes(self, args: Dict[str, Any]) -> Dict[str, Any]:
        codes = validate_string_list(args.get("codes"), "codes", max_items=500)
        data = self.store.load()
        items = data["items"]
        remove_keys = set()
        invalid: List[str] = []
        for code in codes:
            plant = self.db.find_by_identifier(code)
            if plant:
                remove_keys.add(self._item_key(self._list_item(plant)))
            elif normalize_text(code).replace(" ", ""):
                # Auch direkt gegen vorhandene Einträge prüfen (falls Code in DB fehlt)
                remove_keys.add(normalize_text(code).replace(" ", ""))
            else:
                invalid.append(code)
        kept = []
        removed: List[str] = []
        for item in items:
            keys = {
                self._item_key(item),
                str(item.get("code") or "").lower(),
                str(item.get("edvCode") or "").lower(),
            }
            if keys & remove_keys:
                removed.append(str(item.get("code", "")))
            else:
                kept.append(item)
        updated_at = self.store.save(kept)
        return {
            "removed": removed,
            "not_in_list": [c for c in codes if c not in removed and c not in invalid],
            "invalid_codes": invalid,
            "count": len(kept),
            "updatedAt": updated_at,
        }

    def tool_clear_list(self, args: Dict[str, Any]) -> Dict[str, Any]:
        if args.get("confirm") is not True:
            raise ValueError(
                "Zum Leeren der Liste muss 'confirm' auf true gesetzt werden."
            )
        updated_at = self.store.save([])
        return {"cleared": True, "count": 0, "updatedAt": updated_at}


def list_tools() -> Dict[str, Any]:
    return {
        "tools": [
            {
                "name": "pflanzen_search",
                "description": (
                    "Sucht Pflanzen in der PflanzenInfo-Datenbank nach Code, "
                    "wissenschaftlichem oder deutschem Namen. Nutze dies, um "
                    "mehrdeutige oder unklare Namen aufzulösen."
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
                    "oder EDV-Code)."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "identifier": {"type": "string", "description": "6-Buchstaben-Code (z.B. 'Corave') oder EDV-Code (z.B. '737010')"},
                    },
                    "required": ["identifier"],
                },
            },
            {
                "name": "pflanzen_get_list",
                "description": (
                    "Gibt die aktuelle KI-Pflanzenliste zurück, die in PflanzenInfo "
                    "über 'KI-Liste laden' angezeigt wird."
                ),
                "annotations": {"readOnlyHint": True},
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "pflanzen_add_names",
                "description": (
                    "Übernimmt Pflanzennamen (z.B. aus handschriftlichen Notizen) in "
                    "die KI-Liste. Namen werden automatisch aufgelöst. Mehrdeutige "
                    "und nicht gefundene Namen werden zurückgemeldet: dann mit "
                    "pflanzen_search prüfen und die gewünschten Codes mit "
                    "pflanzen_add_codes eindeutig eintragen. clear_existing=true "
                    "ersetzt die komplette Liste."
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
                    },
                    "required": ["names"],
                },
            },
            {
                "name": "pflanzen_add_codes",
                "description": (
                    "Fügt Pflanzen eindeutig über 6-Buchstaben-Code oder EDV-Code "
                    "zur KI-Liste hinzu. clear_existing=true ersetzt die komplette "
                    "Liste."
                ),
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "codes": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Codes (z.B. ['Corave'] oder ['737010'])",
                        },
                        "clear_existing": {
                            "type": "boolean",
                            "default": False,
                            "description": "Wenn true, wird die Liste vorher geleert",
                        },
                    },
                    "required": ["codes"],
                },
            },
            {
                "name": "pflanzen_remove_codes",
                "description": "Entfernt Pflanzen (Code oder EDV-Code) aus der KI-Liste.",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "codes": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Zu entfernende Codes",
                        },
                    },
                    "required": ["codes"],
                },
            },
            {
                "name": "pflanzen_clear_list",
                "description": "Leert die KI-Liste komplett. Nur mit confirm=true.",
                "annotations": {"readOnlyHint": False, "destructiveHint": True},
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "confirm": {"type": "boolean", "description": "Muss true sein"},
                    },
                    "required": ["confirm"],
                },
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
            "pflanzen_remove_codes": self.service.tool_remove_codes,
            "pflanzen_clear_list": self.service.tool_clear_list,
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
    ) -> None:
        self.mcp_handler = mcp_handler
        self.mcp_path = path
        self.auth_token = auth_token
        self.allowed_origins = [o.rstrip("/").lower() for o in allowed_origins]
        self.tls_context = tls_context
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

    do_GET = _handle_unsupported_method
    do_HEAD = _handle_unsupported_method
    do_DELETE = _handle_unsupported_method
    do_OPTIONS = _handle_unsupported_method
    do_PUT = _handle_unsupported_method
    do_PATCH = _handle_unsupported_method

    def do_POST(self) -> None:  # noqa: N802 (http.server-Namensschema)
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
    parsed = parser.parse_args(argv)

    if bool(parsed.tls_cert) != bool(parsed.tls_key):
        parser.error("--tls-cert und --tls-key müssen gemeinsam angegeben werden.")
    if not (1 <= parsed.port <= 65535):
        parser.error("--port muss zwischen 1 und 65535 liegen.")

    service = PflanzenService(
        data_file=Path(parsed.data_file),
        list_file=resolve_list_file(parsed.list_file),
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
            )
        except (OSError, ValueError) as err:
            print(f"pflanzen_mcp: HTTP-Server konnte nicht starten: {err}", file=sys.stderr, flush=True)
            return 1
    return run_stdio(handler)


if __name__ == "__main__":
    sys.exit(main())
