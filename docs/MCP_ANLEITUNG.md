# 🤖 KI-Anbindung über MCP (PflanzenInfo)

> **Kurz & einfach für Kolleg:innen:** Siehe [`CHATGPT_ANLEITUNG.md`](CHATGPT_ANLEITUNG.md)
> – dort steht nur, wie man den fertigen Server-Link in ChatGPT einträgt und
> welche Befehle man nutzen kann. Hosting/Deployment: [`deploy/README.md`](../deploy/README.md).

Mit dem MCP-Server `pflanzen_mcp.py` kann eine KI (z. B. ChatGPT oder Claude)
aus handschriftlichen Aufzeichnungen **Pflanzen selbstständig in PflanzenInfo
eintragen**.

Der Server ist ein **ganz normaler MCP-Server** (JSON-RPC 2.0, Protokolle
`2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`) und spricht beide
üblichen Transporte:

| Transport | Aufruf | Geeignet für |
|-----------|--------|--------------|
| **stdio** (Standard) | `python pflanzen_mcp.py` | Claude Desktop, **ChatGPT-Desktop-App**, Codex, Continue, VS Code, eigene Clients |
| **Streamable HTTP** | `python pflanzen_mcp.py --http` | **ChatGPT im Browser** (über öffentliche HTTPS-URL oder OpenAI Secure MCP Tunnel), Remote-Clients |

Es wird **nur Python 3 (Standardbibliothek)** benötigt – keine Installation
zusätzlicher Pakete.

## Ablauf in Kurzform

1. Foto des Aufschriebs in eine KI mit Bildverständnis geben
   (z. B. ChatGPT oder Claude) → KI liest die Handschrift als Text.
2. Die KI ruft über MCP die Tools des Servers `pflanzen_mcp.py` auf:
   `pflanzen_add_names` → Namen werden in der Datenbank aufgelöst,
   mehrdeutige und unbekannte Namen kommen als Rückmeldung zurück
   (→ KI fragt nach / nutzt `pflanzen_search`).
3. Die Liste landet in `data/ki_liste.json`.
4. In PflanzenInfo starten (über `start.vbs` / `start.bat`) und auf
   **🤖 KI-Liste laden** klicken → die Pflanzen erscheinen in der Auswahl
   und damit in der Ergebnistabelle. Die bisherige Auswahl wird ersetzt
   (der alte Stand bleibt im Verlauf erhalten).

> **Wichtig:** Die App muss über den lokalen Server laufen
> (`start.vbs`, Port 8765). Bei direktem Öffnen der `index.html` blockiert
> der Browser das Laden der `ki_liste.json`.

## Die Tools (Auszug)

| Tool | Art | Zweck |
|------|-----|-------|
| `pflanzen_search` | lesend (`readOnlyHint`) | Pflanze nach Code, wissenschaftlichem oder deutschem Namen suchen |
| `pflanzen_get` | lesend | Detaildaten zu einem Code / EDV-Code abrufen |
| `pflanzen_get_list` | lesend | Aktuelle KI-Liste anzeigen |
| `pflanzen_add_names` | schreibend | Namen (z. B. aus Handschrift) auflösen und zur Liste hinzufügen |
| `pflanzen_add_codes` | schreibend | Pflanzen eindeutig per Code (6 Buchstaben oder EDV-Code) hinzufügen |
| `pflanzen_remove_codes` | schreibend | Pflanzen von der Liste entfernen |
| `pflanzen_clear_list` | schreibend | Liste leeren (erfordert `confirm: true`) |

Lesende Tools sind mit `readOnlyHint` markiert (ChatGPT fragt dafür nicht
nach), schreibende mit `destructiveHint` (ChatGPT fragt vor dem Ausführen
nach). Jedes Tool liefert den Inhalt zusätzlich als `structuredContent`.

## Variante A: Lokale Clients (stdio) – z. B. ChatGPT-Desktop-App, Claude Desktop

### ChatGPT Desktop-App (Windows/macOS)

Die Desktop-App startet lokale MCP-Server selbst (stdio), ganz ohne
öffentliche URL oder Tunnel:

1. ChatGPT-Desktop-App öffnen → **Settings → MCP servers → Add server**.
2. Name z. B. `PflanzenInfo`, Typ **STDIO**.
3. Als Befehl/Argumente eintragen (Pfad an den eigenen Speicherort anpassen):
   - Windows: Befehl `python`, Argumente `C:\Pfad\zu\Davina_Projekt\pflanzen_mcp.py`
   - macOS/Linux: Befehl `python3`, Argumente `/Pfad/zu/Davina_Projekt/pflanzen_mcp.py`
4. Speichern und **Restart** wählen. Der Server erscheint mit den 7 Tools.

Alternativ (die Desktop-App, Codex CLI und Codex-IDE teilen sich diese Datei)
kann man `~/.codex/config.toml` (Windows: `%USERPROFILE%\.codex\config.toml`)
ergänzen:

```toml
[mcp_servers.pflanzeninfo]
command = "python"
args = ["C:\\Pfad\\zu\\Davina_Projekt\\pflanzen_mcp.py"]
```

Den kompletten Pfad findet man in der Desktop-App unter Settings → MCP servers
→ Add server → STDIO (dort werden die Felder Command/Arguments abgefragt).

### Claude Desktop

`claude_desktop_config.json` (Windows: `%APPDATA%\Claude\`,
macOS: `~/Library/Application Support/Claude/`) um folgenden Eintrag
ergänzen – Pfad an den eigenen Speicherort anpassen:

```json
{
  "mcpServers": {
    "pflanzeninfo": {
      "command": "python",
      "args": ["C:\\Pfad\\zu\\Davina_Projekt\\pflanzen_mcp.py"]
    }
  }
}
```

Danach Claude Desktop neu starten.

### Andere lokale MCP-Clients (Continue, VS Code, eigene Clients …)

Jeder Client, der MCP über stdio unterstützt, kann `python pflanzen_mcp.py`
als Server starten (Protokollversion wird beim `initialize` automatisch
ausgehandelt).

## Variante B: ChatGPT im Browser (Streamable HTTP)

ChatGPT im Browser kann **keine** lokalen stdio-Server aufrufen. Es braucht
einen MCP-Endpunkt, den die ChatGPT-Server erreichen können. Dafür gibt es
zwei Wege:

### B1. OpenAI Secure MCP Tunnel (empfohlen, keine öffentliche IP nötig)

Der Tunnel-Client läuft lokal, baut eine ausgehende HTTPS-Verbindung zu
OpenAI auf und leitet MCP-Aufrufe an den lokalen stdio-Server weiter. Der
Rechner braucht **keinen** offenen Port und **keine** öffentliche IP.

1. Tunnel in den OpenAI Platform-Einstellungen anlegen:
   <https://platform.openai.com/settings/organization/tunnels>
   (Berechtigung: Tunnels **Read + Manage**; der Tunnel muss mit dem
   ChatGPT-Workspace verknüpft sein).
2. `tunnel-client` herunterladen (Anleitung im Tunnel-Bereich oder
   <https://github.com/openai/tunnel-client/releases/latest>).
3. Eingeschränkten API-Key mit Tunnels **Read + Use** erzeugen und lokal als
   Umgebungsvariable `CONTROL_PLANE_API_KEY` setzen (nicht in Dateien/Logs
   schreiben).
4. Auf dem Rechner mit dem PflanzenProjekt ausführen:

   ```bat
   set CONTROL_PLANE_API_KEY=sk-...
   tunnel-client init --sample sample_mcp_stdio_local --profile local-stdio ^
     --tunnel-id tunnel_0123456789abcdef0123456789abcdef ^
     --mcp-command "python C:\Pfad\zu\Davina_Projekt\pflanzen_mcp.py"
   tunnel-client doctor --profile local-stdio --explain
   tunnel-client run --profile local-stdio
   ```

   `tunnel-client run` muss laufen, solange ChatGPT den Server nutzen soll.
5. In ChatGPT: <https://chatgpt.com/plugins> → **+** → **Add custom MCP server**
   → unter **Connection** **Tunnel** wählen → den Tunnel auswählen (oder die
   `tunnel_id` einfügen) → Authentifizierung wie vorgegeben → Risikohinweis
   bestätigen → **Create as a plugin**.
6. Den Plugin in der Konversation mit `@PflanzenInfo` auswählen und z. B.
   schreiben: *„Lies diesen Aufschrieb und trage die Pflanzen in PflanzenInfo
   ein."*

Hinweise: Eigene MCP-Plugins mit Schreib-Tools sind je nach ChatGPT-Tarif
und Workspace-Einstellungen eingeschränkt (Stand Dez. 2026; in der Hilfe zu
„Custom MCP servers" prüfen). Nach dem Start von `tunnel-client` einmalig
die Tools in den Plugin-Einstellungen aktualisieren, falls der Server
geändert wurde.

### B2. Öffentliche HTTPS-URL (Reverse Proxy vor `--http`)

Alternativ `pflanzen_mcp.py` im HTTP-Modus starten und über einen Reverse
Proxy (Caddy, nginx, TLS-Terminierung) unter einer öffentlichen HTTPS-URL
erreichbar machen:

```bash
python pflanzen_mcp.py --http --host 127.0.0.1 --port 8766 --path /mcp
```

Dann in ChatGPT unter **Add custom MCP server** die **Server URL**
`https://<eure-domain>/mcp` eintragen (Authentifizierung: „No authentication",
da ChatGPT nur OAuth, nicht statische Bearer-Tokens kennt). Die URL sollte
schwer erratbar sein und nur für den Testzeitraum öffentlich sein.

> **Sicherheit:** `--http` schreibt in `data/ki_liste.json`. Wer den Endpunkt
> erreicht, kann die Liste ändern. Deshalb: Standard-Bind `127.0.0.1` nicht
> ändern, keinen öffentlichen Port freigeben, sondern Tunnel (B1) oder HTTPS-
> Proxy mit Zugriffsschutz (B2) verwenden. Für nicht-ChatGPT-Clients kann ein
> Bearer-Token gesetzt werden (`--auth-token` oder Umgebungsvariable
> `PFLANZEN_AUTH_TOKEN`, Header `Authorization: Bearer <token>`).

### HTTP-Endpunkt im Überblick

- `POST /mcp` – JSON-RPC (einzelne Nachricht oder Batch), Antwort
  `application/json`; Notifications/Responses → `202 Accepted`
- `GET /mcp` und `DELETE /mcp` → `405` (kein SSE-Push, keine Sessions)
- `Content-Type` muss `application/json` sein (sonst `415`), `Accept` muss
  `application/json` oder `text/event-stream` enthalten (sonst `406`),
  Header `MCP-Protocol-Version` wird geprüft (ungültig → `400`)
- `Origin`-Header: lokale Origins (`localhost`, `127.0.0.1`, `[::1]`) sind
  erlaubt; andere nur mit `--allow-origin <origin>` (oder `--allow-origin '*'`)
- Optional: `--auth-token` (Bearer), `--tls-cert`/`--tls-key` (HTTPS direkt)

Manuell testen:

```bash
python3 pflanzen_mcp.py --http --port 8766 &
curl -s http://127.0.0.1:8766/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"0"}}}'
```

## Optionale Argumente

| Argument | Standard | Zweck |
|----------|----------|-------|
| `--data-file <pfad>` | `data/flora_austriaca_full.json` | Pflanzen-Datenbank |
| `--list-file <pfad>` | `data/ki_liste.json` | Ziel der KI-Liste (auch per Umgebungsvariable `PFLANZEN_LIST_FILE`) |
| `--http` | aus (stdio) | Streamable-HTTP-Transport starten |
| `--host <adresse>` | `127.0.0.1` | Bind-Adresse des HTTP-Servers |
| `--port <port>` | `8766` | Port des HTTP-Servers |
| `--path <pfad>` | `/mcp` | MCP-Endpunktpfad |
| `--auth-token <token>` | – | Bearer-Token für HTTP (besser per `PFLANZEN_AUTH_TOKEN`) |
| `--allow-origin <origin>` | – | Zusätzlich erlaubter `Origin` (mehrfach; `*` = alle) |
| `--tls-cert` / `--tls-key` | – | HTTPS-Zertifikat/-Schlüssel (PEM) direkt im Server |

`--data-file`/`--list-file` sind vor allem für Tests gedacht – im
Normalbetrieb nicht nötig.

## Was der Server gut kann – und was nicht

- **Umlaute/Akzente/Schreibfehler:** `suss kirsche`, `Coryllus avellana` oder
  `cor ave` werden trotzdem erkannt (Normalisierung + Fuzzy-Suche).
- **Nummerierung aus Notizen** (`1. …`, `- …`, `• …`) wird entfernt.
- **Mehrdeutige Namen** (`Acer` = 40+ Ahorn-Arten) werden **nicht** geraten,
  sondern mit bis zu 5 Vorschlägen zurückgemeldet. Die KI soll dann
  nachfragen und mit `pflanzen_add_codes` eindeutig eintragen.
- **Nicht gefundene Namen** werden als `not_found` zurückgegeben und nicht
  eingetragen.
- **Der 6-Buchstaben-Code ist nicht eindeutig:** 10.230 Pflanzen teilen sich
  7.641 Codes (Art + Unterarten). Intern wird deshalb der eindeutige `edvCode`
  verwendet. In der App ist die Auswahl weiterhin Code-basiert – bei
  Unterarten erscheint die Hauptart.

## Beispiel-Prompt für die KI

```
Hier ist mein handschriftlicher Aufschrieb (als Text erkannt):

1. Corylus avellana (Haselnuss)
2. Rotbuche
3. Prunus avium
4. Acer pseudoplatanus
5. Quercus robur
6. Urtica dioica
7. Acer

Bitte trage die Pflanzen mit dem Tool pflanzen_add_names in meine
PflanzenInfo-Liste ein (clear_existing=true). Frage bei mehrdeutigen
oder unbekannten Namen nach, statt zu raten.
```

## Manueller stdio-Test (ohne Client)

```bash
python3 - <<'EOF'
import json, subprocess, sys
msgs = [
  {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"test","version":"0"}}},
  {"jsonrpc":"2.0","method":"notifications/initialized"},
  {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"pflanzen_add_names","arguments":{"names":["Corylus avellana","Rotbuche"],"clear_existing":True}}},
  {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"pflanzen_get_list","arguments":{}}}
]
p = subprocess.Popen([sys.executable, "pflanzen_mcp.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
out, _ = p.communicate("\n".join(json.dumps(m) for m in msgs) + "\n")
print(out)
EOF
```

## Tests

```bash
python3 tests/test_pflanzen_mcp.py     # MCP-Server: stdio + Streamable HTTP (13 Tests, echte Datenbank)
node tests/search.test.js              # Suchlogik der App (Code mit Leerzeichen, Umlaute, Tippfehler …)
```

Der HTTP-Transport wurde zusätzlich mit dem offiziellen MCP-Python-SDK-Client
(`mcp.client.streamable_http.streamable_http_client`) end-to-end geprüft.

## Zur Sicherheit

- Der Server schreibt **nur** in `data/ki_liste.json` (atomar über Temp-Datei).
- Eingaben werden validiert (Typen, Länge, Listenlimit 1.000 Einträge,
  Body-Größe max. 1 MB).
- Einträge in `ki_liste.json` werden beim Laden in der App gegen die
  Datenbank geprüft; unbekannte Einträge werden übersprungen und gemeldet.
- Im stdio-Modus gibt es keine Netzwerkzugriffe; im HTTP-Modus nur der
  lokale Listener (Standard `127.0.0.1:8766`), keine Ausführung von Befehlen.
- Keine Secrets im Code: Token nur über Umgebungsvariable/Argument.
