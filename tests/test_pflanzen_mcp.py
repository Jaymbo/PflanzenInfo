#!/usr/bin/env python3
"""
Tests für pflanzen_mcp.py (stdio JSON-RPC und Streamable HTTP).
Aufruf: python3 tests/test_pflanzen_mcp.py
"""
import gzip
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MCP = ROOT / "pflanzen_mcp.py"
DATA = ROOT / "data" / "flora_austriaca_full.json"


def rpc_roundtrip(messages, list_file, data_file=DATA):
    """Startet den Server, sendet Nachrichten, liest Antworten zeilenweise."""
    proc = subprocess.Popen(
        [sys.executable, str(MCP), "--data-file", str(data_file), "--list-file", str(list_file)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8",
    )
    try:
        out_lines = []
        for msg in messages:
            proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        proc.stdin.flush()
        proc.stdin.close()
        for line in proc.stdout:
            line = line.strip()
            if line:
                out_lines.append(json.loads(line))
        proc.wait(timeout=30)
        return out_lines
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdin.close()
        proc.stdout.close()
        proc.stderr.close()


def call(name, args=None, msg_id=1):
    return {
        "jsonrpc": "2.0", "id": msg_id, "method": "tools/call",
        "params": {"name": name, "arguments": args or {}},
    }


def tool_json(resp):
    return json.loads(resp["result"]["content"][0]["text"])


@unittest.skipUnless(DATA.is_file(), "flora_austriaca_full.json fehlt")
class PflanzenMcpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.list_file = Path(self.tmp.name) / "ki_liste.json"
        self.messages = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}]

    def tearDown(self):
        self.tmp.cleanup()

    def run_rpc(self, extra_messages):
        self.messages.extend(extra_messages)
        return rpc_roundtrip(self.messages, self.list_file)

    def test_initialize_and_list_tools(self):
        self.messages.append({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        responses = rpc_roundtrip(self.messages, self.list_file)
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "pflanzeninfo")
        names = {t["name"] for t in responses[1]["result"]["tools"]}
        self.assertIn("pflanzen_add_names", names)
        self.assertIn("pflanzen_get_list", names)

    def test_protocol_version_negotiation(self):
        # Client-Version wird übernommen, wenn der Server sie unterstützt
        for version in ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"):
            responses = rpc_roundtrip(
                [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"protocolVersion": version}}],
                self.list_file,
            )
            result = responses[0]["result"]
            self.assertEqual(result["protocolVersion"], version)
            self.assertIn("tools", result["capabilities"])
            self.assertTrue(result["instructions"])
        # Unbekannte Version → Server antwortet mit seiner neuesten Version
        responses = rpc_roundtrip(
            [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "1999-01-01"}}],
            self.list_file,
        )
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-11-25")

    def test_tool_result_has_text_and_structured_content(self):
        responses = self.run_rpc([
            call("pflanzen_get_list", {}, 1),
        ])
        result = responses[1]["result"]
        text_data = tool_json(responses[1])
        self.assertEqual(result["structuredContent"], text_data)
        self.assertEqual(text_data["count"], 0)

    def test_search_by_code_and_name(self):
        responses = self.run_rpc([
            call("pflanzen_search", {"query": "cor ave"}, 1),
            call("pflanzen_search", {"query": "Haselnuss"}, 2),
            call("pflanzen_search", {"query": "Corylus avellana"}, 3),
        ])
        self.assertEqual(tool_json(responses[1])["results"][0]["code"], "Corave")
        hasel = tool_json(responses[2])["results"]
        self.assertTrue(any(r["code"] == "Corave" for r in hasel))
        sci = tool_json(responses[3])["results"]
        self.assertEqual(sci[0]["scientificName"], "Corylus avellana")

    def test_add_names_resolves_umlauts_typos_and_reports_unknown(self):
        responses = self.run_rpc([
            call("pflanzen_add_names", {"names": [
                "1. Cor ave",
                "Corylus avellana",
                "Suss-Kirsche",
                "Prunus avium subsp. duracina",
                "Völlig falscher Pflanzenname",
            ]}, 1),
            call("pflanzen_get_list", {}, 2),
        ])
        res = tool_json(responses[1])
        codes = [a["code"] for a in res["added"]]
        self.assertIn("Corave", codes)
        self.assertIn("Pruavi", codes)
        self.assertEqual(res["not_found"], ["Völlig falscher Pflanzenname"])
        # Doppelte Corylus (Corave + Corylus avellana) nur einmal
        self.assertEqual(codes.count("Corave"), 1)
        # Prunus avium + Unterart duracina = zwei verschiedene edvCodes
        pru = [a for a in res["added"] if a["code"] == "Pruavi"]
        self.assertEqual(len(pru), 2)
        stored = tool_json(responses[2])
        self.assertEqual(stored["count"], len(res["added"]))
        self.assertTrue(stored["updatedAt"])

    def test_ambiguous_and_fuzzy(self):
        responses = self.run_rpc([
            call("pflanzen_add_names", {"names": ["Acer"]}, 1),
            call("pflanzen_add_names", {"names": ["Coryllus avellana"]}, 2),
        ])
        res = tool_json(responses[1])
        self.assertEqual(len(res["ambiguous"]), 1)
        self.assertTrue(res["ambiguous"][0]["candidates"])
        fuzzy = tool_json(responses[2])
        self.assertEqual([a["code"] for a in fuzzy["added"]], ["Corave"])

    def test_add_codes_clear_and_remove(self):
        responses = self.run_rpc([
            call("pflanzen_add_codes", {"codes": ["Corave", "737010", "Xxxxxx"]}, 1),
            call("pflanzen_remove_codes", {"codes": ["Corave"]}, 2),
            call("pflanzen_add_codes", {"codes": ["Pruavi"], "clear_existing": True}, 3),
            call("pflanzen_add_names", {"names": ["Corave"], "clear_existing": True}, 4),
        ])
        r1 = tool_json(responses[1])
        self.assertEqual([a["code"] for a in r1["added"]], ["Corave", "Pruavi"])
        self.assertEqual(r1["invalid_codes"], ["Xxxxxx"])
        r2 = tool_json(responses[2])
        self.assertEqual(r2["removed"], ["Corave"])
        self.assertEqual(r2["count"], 1)
        r3 = tool_json(responses[3])
        self.assertEqual(r3["count"], 1)
        self.assertEqual(tool_json(responses[4])["count"], 1)

    def test_clear_list_requires_confirm(self):
        responses = self.run_rpc([
            call("pflanzen_clear_list", {}, 1),
            call("pflanzen_clear_list", {"confirm": True}, 2),
        ])
        self.assertTrue(responses[1]["result"].get("isError"))
        self.assertTrue(tool_json(responses[2])["cleared"])

    def test_invalid_input_returns_error_not_crash(self):
        responses = self.run_rpc([
            call("pflanzen_add_names", {"names": "kein array"}, 1),
            call("pflanzen_search", {"query": ""}, 2),
            call("pflanzen_add_names", {"names": [" " + "x" * 300]}, 3),
            call("pflanzen_get", {"identifier": "Corave"}, 4),
            {"jsonrpc": "2.0", "id": 5, "method": "unbekannt"},
        ])
        self.assertTrue(responses[1]["result"].get("isError"))
        self.assertTrue(responses[2]["result"].get("isError"))
        self.assertTrue(responses[3]["result"].get("isError"))
        detail = tool_json(responses[4])
        self.assertTrue(detail["found"])
        self.assertEqual(detail["scientificName"], "Corylus avellana")
        self.assertIn("error", responses[5])


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http_post(url, payload, headers=None, raw_body=None):
    """Sendet POST an den MCP-HTTP-Endpunkt; liefert (status, json_oder_none)."""
    data = raw_body if raw_body is not None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    request.add_header("Content-Type", "application/json")
    request.add_header("Accept", "application/json, text/event-stream")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = response.read()
            status = response.status
    except urllib.error.HTTPError as err:
        body = err.read()
        status = err.code
    parsed = json.loads(body.decode("utf-8")) if body else None
    return status, parsed


@unittest.skipUnless(DATA.is_file(), "flora_austriaca_full.json fehlt")
class PflanzenMcpHttpTest(unittest.TestCase):
    """Tests für den Streamable-HTTP-Transport (--http)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.list_file = Path(self.tmp.name) / "ki_liste.json"
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.procs = []

    def tearDown(self):
        for proc in self.procs:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream:
                    stream.close()
        self.tmp.cleanup()

    def start_http(self, *extra_args, env=None):
        proc = subprocess.Popen(
            [
                sys.executable, str(MCP), "--http",
                "--port", str(self.port),
                "--data-file", str(DATA),
                "--list-file", str(self.list_file),
                *extra_args,
            ],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", env=env,
        )
        self.procs.append(proc)
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.2):
                    return proc
            except OSError:
                if proc.poll() is not None:
                    self.fail(f"Server beendet: {proc.stderr.read()}")
                time.sleep(0.05)
        self.fail("HTTP-Server nicht erreichbar")

    def initialize(self, headers=None):
        status, payload = http_post(self.url, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        }, headers=headers)
        return status, payload

    def test_initialize_and_tool_call_over_http(self):
        self.start_http()
        status, payload = self.initialize()
        self.assertEqual(status, 200)
        self.assertEqual(payload["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", payload["result"]["capabilities"])

        # Notification → 202 Accepted ohne Body
        status, payload = http_post(self.url, {
            "jsonrpc": "2.0", "method": "notifications/initialized",
        })
        self.assertEqual(status, 202)
        self.assertIsNone(payload)

        # tools/list
        status, payload = http_post(self.url, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/list",
        })
        self.assertEqual(status, 200)
        names = {t["name"] for t in payload["result"]["tools"]}
        self.assertIn("pflanzen_add_names", names)

        # tools/call
        status, payload = http_post(self.url, call(
            "pflanzen_add_names", {"names": ["Cor ave", "Rotbuche"], "clear_existing": True}, 3
        ))
        self.assertEqual(status, 200)
        added = json.loads(payload["result"]["content"][0]["text"])
        self.assertEqual([a["code"] for a in added["added"]], ["Corave", "Fagsyl"])
        self.assertEqual(payload["result"]["structuredContent"], added)

        status, payload = http_post(self.url, call("pflanzen_get_list", {}, 4))
        self.assertEqual(json.loads(payload["result"]["content"][0]["text"])["count"], 2)

    def test_http_errors(self):
        self.start_http()
        # Falscher Pfad → 404
        status, payload = http_post(f"http://127.0.0.1:{self.port}/falsch", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/list",
        })
        self.assertEqual(status, 404)
        # GET → 405 (kein SSE-Push nötig)
        try:
            urllib.request.urlopen(self.url, timeout=5)
            self.fail("GET sollte 405 liefern")
        except urllib.error.HTTPError as err:
            self.assertEqual(err.code, 405)
            self.assertEqual(err.headers.get("Allow"), "POST")
            err.close()
        # Ungültiger JSON-Body → 400
        status, payload = http_post(self.url, None, raw_body=b"{kaputt")
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], -32700)
        # Unbekannte Protokollversion im Header → 400
        status, payload = http_post(
            self.url,
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"MCP-Protocol-Version": "1999-01-01"},
        )
        self.assertEqual(status, 400)
        # Falscher Content-Type → 415
        request = urllib.request.Request(self.url, data=b"{}", method="POST")
        request.add_header("Content-Type", "text/plain")
        try:
            urllib.request.urlopen(request, timeout=5)
            self.fail("text/plain sollte 415 liefern")
        except urllib.error.HTTPError as err:
            self.assertEqual(err.code, 415)
            err.close()

    def test_bearer_token(self):
        self.start_http("--auth-token", "geheim123")
        # Ohne Token → 401
        status, payload = self.initialize()
        self.assertEqual(status, 401)
        # Falsches Token → 401
        status, _ = self.initialize({"Authorization": "Bearer falsch"})
        self.assertEqual(status, 401)
        # Richtiges Token → 200
        status, payload = self.initialize({"Authorization": "Bearer geheim123"})
        self.assertEqual(status, 200)

    def test_origin_check(self):
        self.start_http("--allow-origin", "https://chatgpt.com")
        status, _ = self.initialize({"Origin": "https://boese.example"})
        self.assertEqual(status, 403)
        status, _ = self.initialize({"Origin": "https://chatgpt.com"})
        self.assertEqual(status, 200)
        status, _ = self.initialize({"Origin": "http://localhost:8765"})
        self.assertEqual(status, 200)



def rpc_roundtrip_state(messages, list_file, state_file, data_file=DATA):
    proc = subprocess.Popen(
        [sys.executable, str(MCP), "--data-file", str(data_file),
         "--list-file", str(list_file), "--state-file", str(state_file)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8",
    )
    try:
        out_lines = []
        for msg in messages:
            proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        proc.stdin.flush()
        proc.stdin.close()
        for line in proc.stdout:
            line = line.strip()
            if line:
                out_lines.append(json.loads(line))
        proc.wait(timeout=30)
        return out_lines
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdin.close()
        proc.stdout.close()
        proc.stderr.close()


@unittest.skipUnless(DATA.is_file(), "flora_austriaca_full.json fehlt")
class PflanzenSharedTest(unittest.TestCase):
    """Tests für gemeinsame Erweiterungen: Pflanzen, Kategorien, Werte, Listen."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.list_file = Path(self.tmp.name) / "ki_liste.json"
        self.state_file = Path(self.tmp.name) / "shared_state.json"
        self.messages = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}]

    def tearDown(self):
        self.tmp.cleanup()

    def run_rpc(self, extra_messages):
        self.messages.extend(extra_messages)
        return rpc_roundtrip_state(self.messages, self.list_file, self.state_file)

    def test_add_plant_and_search(self):
        responses = self.run_rpc([
            call("pflanzen_add_plants", {"plants": [{
                "scientificName": "Testus botanicus",
                "germanName": "Testpflanze",
                "family": "Testaceae",
            }]}, 1),
            call("pflanzen_search", {"query": "Testus"}, 2),
        ])
        added = tool_json(responses[1])
        self.assertEqual(len(added["added"]), 1)
        self.assertEqual(added["added"][0]["code"], "Tesbot")
        self.assertTrue(added["added"][0]["edvCode"].startswith("C"))
        hits = tool_json(responses[2])["results"]
        self.assertTrue(any(h["scientificName"] == "Testus botanicus" for h in hits))

        responses = self.run_rpc([
            call("pflanzen_get", {"identifier": "Tesbot"}, 3),
        ])
        detail = tool_json(responses[-1])
        self.assertTrue(detail["found"])
        self.assertEqual(detail["germanName"], "Testpflanze")

    def test_add_category_and_values(self):
        responses = self.run_rpc([
            call("pflanzen_add_category", {
                "label": "Rote Liste AT 2017",
                "group": "Schutz & Gefährdung",
                "source": "roteListeAT2017",
                "source_info": {"name": "Rote Liste AT 2017", "citation": "Testzitat"},
            }, 1),
            call("pflanzen_set_values", {
                "category": "rote_liste_at_2017",
                "values": {"Corave": "LC", "Pruavi": "VU", "Xyzzyplugh": "X"},
            }, 2),
            call("pflanzen_get_values", {"category": "rote_liste_at_2017"}, 3),
            call("pflanzen_get", {"identifier": "Corave"}, 4),
            call("pflanzen_info", {}, 5),
        ])
        cat = tool_json(responses[1])
        self.assertEqual(cat["status"], "created")
        self.assertEqual(cat["category"]["key"], "rote_liste_at_2017")
        vals = tool_json(responses[2])
        self.assertEqual(vals["set"], 2)
        self.assertEqual(vals["not_found"], ["Xyzzyplugh"])
        got = tool_json(responses[3])
        self.assertEqual(got["count"], 2)
        detail = tool_json(responses[4])
        self.assertEqual(detail["rote_liste_at_2017"], "LC")
        info = tool_json(responses[5])
        self.assertTrue(any(c["key"] == "rote_liste_at_2017" for c in info["custom_categories"]))

        # Unbekannte Kategorie -> Fehler
        responses = self.run_rpc([
            call("pflanzen_set_values", {"category": "gibt_es_nicht", "values": {"Corave": "x"}}, 6),
        ])
        self.assertTrue(responses[-1]["result"].get("isError"))

    def test_lists_create_add_and_delete(self):
        responses = self.run_rpc([
            call("pflanzen_list_create", {"name": "Projekt Garten", "description": "Test"}, 1),
            call("pflanzen_add_names", {"names": ["Corave", "Pruavi"], "list": "projekt_garten"}, 2),
            call("pflanzen_list_list", {}, 3),
            call("pflanzen_get_list", {"list": "projekt_garten"}, 4),
            call("pflanzen_list_delete", {"id": "projekt_garten"}, 5),
            call("pflanzen_list_delete", {"id": "projekt_garten", "confirm": True}, 6),
        ])
        created = tool_json(responses[1])
        self.assertTrue(created["created"])
        self.assertEqual(created["id"], "projekt_garten")
        added = tool_json(responses[2])
        self.assertEqual(added["count"], 2)
        lists = tool_json(responses[3])["lists"]
        self.assertTrue(any(l["id"] == "projekt_garten" and l["count"] == 2 for l in lists))
        got = tool_json(responses[4])
        self.assertEqual(got["count"], 2)
        self.assertTrue(responses[5]["result"].get("isError"))
        self.assertTrue(tool_json(responses[6])["deleted"])


    def test_values_metadata_check_and_replace(self):
        responses = self.run_rpc([
            call("pflanzen_add_category", {"label": "Rote Liste Test", "source": "rlTest"}, 1),
            call("pflanzen_set_values", {
                "category": "rote_liste_test",
                "values": [
                    {"identifier": "Corave", "value": "LC", "url": "https://example.org/rl.pdf", "page": 12, "source": "rlTest"},
                    {"identifier": "Pruavi", "value": "VU", "url": "https://example.org/rl.pdf", "page": 34},
                ],
            }, 2),
            call("pflanzen_get_values", {"category": "rote_liste_test"}, 3),
            call("pflanzen_get", {"identifier": "Corave"}, 4),
            call("pflanzen_check_values", {
                "category": "rote_liste_test",
                "expected": ["Corave", {"identifier": "Pruavi", "value": "LC"}, "Fagsyl", "Xyzzyplugh"],
            }, 5),
            call("pflanzen_get_missing_values", {"category": "rote_liste_test", "limit": 5}, 6),
            call("pflanzen_set_values", {
                "category": "rote_liste_test", "values": {"Corave": "EN"}, "replace_all": True,
            }, 7),
            call("pflanzen_get_values", {"category": "rote_liste_test"}, 8),
        ])
        got = tool_json(responses[3])
        first = next(v for v in got["values"] if v["code"] == "Corave")
        self.assertEqual(first["value"]["value"], "LC")
        self.assertEqual(first["value"]["page"], 12)
        self.assertEqual(first["value"]["url"], "https://example.org/rl.pdf")
        detail = tool_json(responses[4])
        self.assertEqual(detail["rote_liste_test"]["value"], "LC")
        check = tool_json(responses[5])
        self.assertIn("Fagsyl", check["missing"])
        self.assertIn("Xyzzyplugh", check["unknown"])
        self.assertEqual(check["mismatch"][0]["identifier"], "Pruavi")
        self.assertEqual(check["mismatch"][0]["expected"], "LC")
        missing = tool_json(responses[6])
        self.assertGreater(missing["missing_count"], 10000)
        self.assertEqual(len(missing["missing"]), 5)
        replaced = tool_json(responses[7])
        self.assertTrue(replaced["replace_all"])
        self.assertEqual(replaced["total_values"], 1)
        after = tool_json(responses[8])
        self.assertEqual(after["count"], 1)
        self.assertEqual(after["values"][0]["value"], "EN")

    def test_list_mode_all_includes_new_plants(self):
        responses = self.run_rpc([
            call("pflanzen_list_create", {"name": "Alle Arten", "mode": "all"}, 1),
            call("pflanzen_get_list", {"list": "alle_arten"}, 2),
            call("pflanzen_add_plants", {"plants": [{"scientificName": "Auto Testus", "germanName": "Auto"}]}, 3),
            call("pflanzen_get_list", {"list": "alle_arten"}, 4),
        ])
        created = tool_json(responses[1])
        self.assertEqual(created["mode"], "all")
        before = tool_json(responses[2])
        self.assertGreater(before["count"], 10000)
        after = tool_json(responses[4])
        self.assertEqual(after["count"], before["count"] + 1)
        self.assertTrue(any(it["scientificName"] == "Auto Testus" for it in after["items"]))

    def test_validate_lists_detects_missing_plants(self):
        responses = self.run_rpc([
            call("pflanzen_list_create", {"name": "Prüfliste"}, 1),
            call("pflanzen_add_names", {"names": ["Corave"], "list": "prufliste"}, 2),
        ])
        self.assertTrue(tool_json(responses[1])["created"])
        # Künstlich einen nicht existierenden Eintrag in die Liste schreiben
        state = json.loads(self.state_file.read_text(encoding="utf-8"))
        state["lists"]["prufliste"]["items"].append({
            "code": "Xxxxxx", "edvCode": "99999999", "scientificName": "Geisterpflanze",
            "germanName": "", "addedAt": "2026-01-01T00:00:00+00:00",
        })
        self.state_file.write_text(json.dumps(state), encoding="utf-8")
        responses = self.run_rpc([
            call("pflanzen_validate_lists", {}, 3),
        ])
        res = tool_json(responses[-1])
        self.assertFalse(res["all_ok"])
        lst = res["lists"][0]
        self.assertEqual(lst["count"], 2)
        self.assertEqual(lst["found"], 1)
        self.assertEqual(lst["missing_count"], 1)
        self.assertEqual(lst["missing"][0]["scientificName"], "Geisterpflanze")

    def test_category_missing_semantics_and_base_update(self):
        responses = self.run_rpc([
            call("pflanzen_add_category", {
                "label": "Rote Liste 2017",
                "missing_label": "?",
                "missing_note": "Nicht im Dokument vorhanden (nicht gefährdet oder nicht bewertet)",
            }, 1),
            call("pflanzen_add_category", {
                "key": "roteListeAT2022", "label": "Rote Liste AT (Schratt-Ehrendorfer 2022)",
                "update_existing": True, "missing_label": "?",
                "missing_note": "Nicht im Dokument vorhanden",
            }, 2),
            call("pflanzen_add_category", {
                "label": "Rote Liste neu", "missing_policy": "not_endangered",
            }, 3),
            call("pflanzen_info", {}, 4),
        ])
        cat = tool_json(responses[1])["category"]
        self.assertEqual(cat["missing_label"], "?")
        self.assertIn("Nicht im Dokument", cat["missing_note"])
        base = tool_json(responses[2])
        self.assertEqual(base["category"]["key"], "roteListeAT2022")
        info = tool_json(responses[4])
        keys = {c["key"]: c for c in info["custom_categories"]}
        self.assertEqual(keys["rote_liste_2017"]["missing_label"], "?")
        self.assertEqual(keys["roteListeAT2022"]["missing_note"], "Nicht im Dokument vorhanden")
        self.assertEqual(keys["rote_liste_neu"]["missing_label"], "nicht gefährdet")
        self.assertEqual(keys["rote_liste_neu"]["missing_policy"], "not_endangered")

    def test_mcp_report_problem_and_feature(self):
        responses = self.run_rpc([
            call("pflanzen_report_problem", {
                "text": "Bitte eine Excel-Funktion für Listen ergänzen.",
                "kind": "feature", "page": "Liste Garten",
            }, 1),
            call("pflanzen_get_problems", {"status": "open"}, 2),
        ])
        rep = tool_json(responses[1])
        self.assertTrue(rep["reported"])
        self.assertEqual(rep["problem"]["kind"], "feature")
        self.assertEqual(rep["problem"]["source"], "mcp")
        got = tool_json(responses[2])
        self.assertEqual(got["count"], 1)
        self.assertEqual(got["problems"][0]["id"], rep["id"])
        self.assertEqual(got["problems"][0]["kind"], "feature")

    def test_berner_and_cites_removed_from_categories(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("pflanzen_mcp_mod", MCP)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertNotIn("bernerKonvention", mod.base_category_keys())
        self.assertNotIn("citesAnhang", mod.base_category_keys())


    def test_add_entries_biotoptyp_update_and_profiles(self):
        responses = self.run_rpc([
            call("pflanzen_list_create", {"name": "Feld 1", "id": "feld1"}, 1),
            call("pflanzen_add_entries", {
                "list": "feld1", "clear_existing": True,
                "entries": [
                    {"raw": "Picea ab.", "name": "Picea abies", "biotoptyp": "Biotoptyp 1 Wald"},
                    {"raw": "Calluna vulg.", "name": "Calluna vulgaris", "biotoptyp": "Biotoptyp 2 Zwergstrauchheide"},
                    {"raw": "Foo bar", "name": "Foo bar", "biotoptyp": "Biotoptyp 2 Zwergstrauchheide"},
                ],
            }, 2),
            call("pflanzen_get_list", {"list": "feld1"}, 3),
            call("pflanzen_update_list_item", {"list": "feld1", "code": "Picabi", "biotoptyp": "Biotoptyp 3 Moor"}, 4),
            call("pflanzen_update_list_item", {"list": "feld1", "code": "Calluna vulgaris", "new_code": "Corave"}, 5),
            call("pflanzen_update_list_item", {"list": "feld1", "code": "Corave", "remove": True}, 6),
            call("pflanzen_profile_save", {"name": "Testprofil", "id": "testprofil",
                                           "columns": ["scientificName", "germanName"],
                                           "labels": {"scientificName": "Lateinischer Artname"}}, 7),
            call("pflanzen_profile_list", {}, 8),
        ])
        add = tool_json(responses[2])
        self.assertEqual(len(add["added"]), 2)
        self.assertEqual(len(add["not_found"]), 1)
        self.assertEqual(add["not_found"][0]["raw"], "Foo bar")

        lst = tool_json(responses[3])
        self.assertEqual(lst["count"], 2)
        by_code = {it["code"]: it for it in lst["items"]}
        self.assertEqual(by_code["Picabi"]["biotoptyp"], "Biotoptyp 1 Wald")
        self.assertEqual(by_code["Picabi"]["rawName"], "Picea ab.")
        self.assertEqual(by_code["Calvul"]["biotoptyp"], "Biotoptyp 2 Zwergstrauchheide")

        upd = tool_json(responses[4])
        self.assertEqual(upd["item"]["biotoptyp"], "Biotoptyp 3 Moor")
        rep = tool_json(responses[5])
        self.assertEqual(rep["item"]["scientificName"], "Corylus avellana")
        rem = tool_json(responses[6])
        self.assertEqual(rem["count"], 1)

        prof = tool_json(responses[7])
        self.assertTrue(prof["saved"])
        self.assertEqual(prof["profile"]["labels"]["scientificName"], "Lateinischer Artname")
        plist = tool_json(responses[8])
        self.assertEqual(plist["count"], 1)
        self.assertEqual(plist["profiles"][0]["id"], "testprofil")


@unittest.skipUnless(DATA.is_file(), "flora_austriaca_full.json fehlt")
class PflanzenStaticHttpTest(unittest.TestCase):
    """Statische Web-App + gemeinsame JSON-Dateien über den HTTP-Server."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.list_file = Path(self.tmp.name) / "ki_liste.json"
        self.state_file = Path(self.tmp.name) / "shared_state.json"
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.proc = subprocess.Popen(
            [sys.executable, str(MCP), "--http", "--port", str(self.port),
             "--data-file", str(DATA), "--list-file", str(self.list_file),
             "--state-file", str(self.state_file)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8",
        )
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.2):
                    break
            except OSError:
                if self.proc.poll() is not None:
                    self.fail(f"Server beendet: {self.proc.stderr.read()}")
                time.sleep(0.05)

    def tearDown(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        for stream in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            if stream:
                stream.close()
        self.tmp.cleanup()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=10) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers.get("Content-Type", ""), err.read()

    def get_with_headers(self, path, headers):
        req = urllib.request.Request(self.base + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as err:
            return err.code, err.headers, err.read()

    def test_shared_state_gzip(self):
        """Dynamische shared_state.json wird komprimiert und per ETag revalidiert."""
        # State-Datei anlegen (sonst existiert sie noch nicht -> kein ETag)
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Gzip Test", "id": "gzip_test", "items": [{"code": "Picabi"}],
        })
        self.assertIn(status, (200, 201), payload)
        status, headers, body = self.get_with_headers(
            "/data/shared_state.json", {"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Encoding"), "gzip")
        self.assertIn("Accept-Encoding", headers.get("Vary", ""))
        self.assertIn("lists", json.loads(gzip.decompress(body)))
        etag = headers.get("ETag")
        self.assertTrue(etag)
        # Unveränderte Datei -> 304 Not Modified
        status, headers, body = self.get_with_headers(
            "/data/shared_state.json", {"Accept-Encoding": "gzip", "If-None-Match": etag})
        self.assertEqual(status, 304)
        self.assertEqual(body, b"")

    def test_plants_index_and_cache_headers(self):
        status, ctype, body = self.get("/data/plants_index.json")
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        data = json.loads(body)
        self.assertGreater(len(data), 1000)
        self.assertIn("scientificName", data[0])
        # Statische Assets/Index mit Cache-Header, HTML ohne langes Caching
        req = urllib.request.Request(self.base + "/js/app.js")
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertIn("max-age=", resp.headers.get("Cache-Control", ""))
        req = urllib.request.Request(self.base + "/data/plants_index.json")
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertIn("max-age=86400", resp.headers.get("Cache-Control", ""))
        req = urllib.request.Request(self.base + "/")
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")

    def test_static_app_and_state(self):
        status, ctype, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b"PflanzenInfo", body)
        status, ctype, body = self.get("/js/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"function init", body)
        status, ctype, body = self.get("/data/shared_state.json")
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        self.assertIn("lists", json.loads(body))
        # Interne Dateien nicht öffentlich
        status, _, _ = self.get("/pflanzen_mcp.py")
        self.assertEqual(status, 404)
        status, _, _ = self.get("/.git/config")
        self.assertEqual(status, 404)
        # MCP-Pfad bleibt POST-only
        status, _, _ = self.get("/mcp")
        self.assertEqual(status, 405)

    def test_list_save_and_delete_api(self):
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Mein Garten",
            "description": "Testliste",
            "mode": "manual",
            "items": [{"code": "Corave"}, {"code": "Pruavi"}],
        })
        self.assertEqual(status, 201)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["status"], "created")
        self.assertEqual(payload["id"], "mein_garten")
        self.assertEqual(payload["count"], 2)

        # Gleicher Name ohne overwrite -> Fehler
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Mein Garten", "items": ["Corave"],
        })
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

        # Mit overwrite -> aktualisieren
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Mein Garten", "overwrite": True, "items": ["Corave"],
        })
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "updated")
        self.assertEqual(payload["count"], 1)

        # GET /api/lists
        with urllib.request.urlopen(self.base + "/api/lists", timeout=10) as resp:
            lists = json.loads(resp.read())
        self.assertTrue(any(l["id"] == "mein_garten" and l["count"] == 1 for l in lists["lists"]))

        # Löschen
        status, payload = http_post(self.base + "/api/lists/delete", {
            "id": "mein_garten", "confirm": True,
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["deleted"])

    def test_edit_value_api_with_evidence_and_remove(self):
        # Manuellen Wert mit Quelle/Seite/Nachweis setzen
        status, payload = http_post(self.base + "/api/values", {
            "plant": {"code": "Corave", "edvCode": "264010"},
            "category": "roteListeAT2022",
            "value": "EN",
            "evidence": "source",
            "url": "https://example.org/rl.pdf",
            "page": 7,
            "source": "Rote Liste Test",
            "note": "manuell geprüft",
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["set"], 1)

        status, payload = http_post(self.base + "/mcp", call("pflanzen_get", {"identifier": "264010"}, 1))
        detail = json.loads(payload["result"]["content"][0]["text"])
        self.assertEqual(detail["roteListeAT2022"]["value"], "EN")
        self.assertEqual(detail["roteListeAT2022"]["evidence"], "source")
        self.assertEqual(detail["roteListeAT2022"]["page"], 7)

        # Entfernen -> Basiswert kommt wieder
        status, payload = http_post(self.base + "/api/values", {
            "plant": {"code": "Corave", "edvCode": "264010"},
            "category": "roteListeAT2022",
            "remove": True,
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["deleted"])
        status, payload = http_post(self.base + "/mcp", call("pflanzen_get", {"identifier": "264010"}, 2))
        detail = json.loads(payload["result"]["content"][0]["text"])
        self.assertNotEqual(detail.get("roteListeAT2022"), "EN")
        self.assertFalse(isinstance(detail.get("roteListeAT2022"), dict) and detail["roteListeAT2022"].get("value") == "EN")

    def test_add_plant_api(self):
        status, payload = http_post(self.base + "/api/plants", {
            "plants": [{"scientificName": "Frontendus testus", "germanName": "Frontend-Testpflanze"}],
        })
        self.assertEqual(status, 201)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["added"][0]["scientificName"], "Frontendus testus")
        # Leere Pflanze -> 400
        status, payload = http_post(self.base + "/api/plants", {"plants": [{}]})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

    def test_problem_report_and_resolve(self):
        # Web-Formular meldet ein Problem
        status, payload = http_post(self.base + "/api/problems", {
            "text": "Der Wert bei Corave stimmt nicht.",
            "page": "http://example/page",
        })
        self.assertEqual(status, 201)
        self.assertTrue(payload["ok"])
        pid = payload["id"]
        self.assertTrue(pid.startswith("p_"))

        # Leere Meldung -> 400
        status, _ = http_post(self.base + "/api/problems", {"text": "   "})
        self.assertEqual(status, 400)

        # MCP: offene Probleme abrufen
        status, payload = http_post(self.base + "/mcp", call("pflanzen_get_problems", {}, 1))
        self.assertEqual(status, 200)
        data = json.loads(payload["result"]["content"][0]["text"])
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["problems"][0]["id"], pid)
        self.assertEqual(data["problems"][0]["text"], "Der Wert bei Corave stimmt nicht.")

        # MCP: Problem als gelöst markieren
        status, payload = http_post(self.base + "/mcp", call(
            "pflanzen_resolve_problem", {"id": pid, "note": "behoben"}, 2
        ))
        self.assertEqual(status, 200)
        res = json.loads(payload["result"]["content"][0]["text"])
        self.assertTrue(res["resolved"])
        self.assertEqual(res["problem"]["status"], "resolved")

        status, payload = http_post(self.base + "/mcp", call("pflanzen_get_problems", {}, 3))
        data = json.loads(payload["result"]["content"][0]["text"])
        self.assertEqual(data["count"], 0)


    def test_overwrite_list_preserves_biotoptyp(self):
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Bio Liste", "id": "bio_liste", "overwrite": True,
            "items": [
                {"code": "Picabi", "scientificName": "Picea abies", "biotoptyp": "Biotoptyp 1 Wald"},
                {"code": "Calvul", "scientificName": "Calluna vulgaris", "biotoptyp": "Biotoptyp 2 Zwergstrauchheide"},
            ],
        })
        self.assertEqual(status, 201, payload)
        # Überschreiben nur mit Codes (ohne Biotoptyp) -> Biotoptyp bleibt erhalten
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Bio Liste", "id": "bio_liste", "overwrite": True,
            "items": [{"code": "Picabi"}, {"code": "Calvul"}],
        })
        self.assertEqual(status, 200, payload)
        status, _, body = self.get("/api/lists/bio_liste")
        self.assertEqual(status, 200)
        data = json.loads(body)
        by_code = {it["code"]: it for it in data["items"]}
        self.assertEqual(by_code["Picabi"].get("biotoptyp"), "Biotoptyp 1 Wald")
        self.assertEqual(by_code["Calvul"].get("biotoptyp"), "Biotoptyp 2 Zwergstrauchheide")

    def test_overwrite_by_name_updates_custom_id_list(self):
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Mein Spezial", "id": "spezial_id", "overwrite": True,
            "items": [{"code": "Picabi", "biotoptyp": "Biotoptyp 1 Wald"}],
        })
        self.assertEqual(status, 201, payload)
        # Überschreiben nur per Name (ohne id) -> bestehende Liste mit Custom-ID wird aktualisiert
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Mein Spezial", "overwrite": True,
            "items": [{"code": "Picabi"}, {"code": "Calvul"}],
        })
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["id"], "spezial_id")
        self.assertEqual(payload["count"], 2)
        status, _, body = self.get("/api/lists")
        ids = [l["id"] for l in json.loads(body)["lists"]]
        self.assertIn("spezial_id", ids)
        self.assertNotIn("mein_spezial", ids)

    def test_standard_list_can_be_deleted_and_stays_gone(self):
        # Standardliste anlegen/überschreiben und löschen
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Standardliste", "id": "ki", "overwrite": True,
            "items": [{"code": "Picabi"}],
        })
        self.assertIn(status, (200, 201), payload)
        status, payload = http_post(self.base + "/api/lists/delete", {"id": "ki", "confirm": True})
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["deleted"])
        status, _, body = self.get("/api/lists")
        ids = [l["id"] for l in json.loads(body)["lists"]]
        self.assertNotIn("ki", ids)

    def test_excel_export_and_profiles_api(self):
        # Liste mit Biotoptypen anlegen
        status, payload = http_post(self.base + "/api/lists", {
            "name": "Export Test", "id": "export_test", "overwrite": True,
            "items": [
                {"code": "Picabi", "scientificName": "Picea abies", "biotoptyp": "Biotoptyp 1 Wald"},
                {"code": "Corave", "scientificName": "Corylus avellana", "biotoptyp": "Biotoptyp 1 Wald"},
                {"code": "Calvul", "scientificName": "Calluna vulgaris", "biotoptyp": "Biotoptyp 2 Zwergstrauchheide"},
            ],
        })
        self.assertEqual(status, 201, payload)
        self.assertEqual(payload["count"], 3)

        # Liste lesen
        status, _, body = self.get("/api/lists/export_test")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["items"][0]["biotoptyp"], "Biotoptyp 1 Wald")

        # Biotoptyp eines Eintrags ändern
        status, payload = http_post(self.base + "/api/lists/export_test/items", {
            "code": "Calvul", "biotoptyp": "Biotoptyp 3 Moor",
        })
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["item"]["biotoptyp"], "Biotoptyp 3 Moor")

        # Profil speichern und auflisten
        status, payload = http_post(self.base + "/api/profiles", {
            "name": "Testprofil", "id": "testprofil",
            "columns": ["scientificName", "germanName"],
            "labels": {"scientificName": "Lateinischer Artname", "germanName": "Deutscher Artname"},
        })
        self.assertEqual(status, 200, payload)
        status, _, body = self.get("/api/profiles")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["profiles"][0]["id"], "testprofil")

        # Excel-Export: ein Tabellenblatt pro Biotoptyp
        req = urllib.request.Request(
            self.base + "/api/export",
            data=json.dumps({"list": "export_test", "profile": "testprofil"}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("spreadsheetml", resp.headers.get("Content-Type", ""))
            xlsx = resp.read()
        import io
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(xlsx))
        self.assertEqual(sorted(wb.sheetnames), ["Biotoptyp 1 Wald", "Biotoptyp 3 Moor"])
        ws = wb["Biotoptyp 1 Wald"]
        self.assertEqual([c.value for c in ws[1]], ["Lateinischer Artname", "Deutscher Artname"])
        self.assertEqual(ws.max_row, 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
