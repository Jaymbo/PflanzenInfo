#!/usr/bin/env python3
"""
Tests für pflanzen_mcp.py (stdio JSON-RPC und Streamable HTTP).
Aufruf: python3 tests/test_pflanzen_mcp.py
"""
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
