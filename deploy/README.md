# PflanzenInfo hosten (Server / Firma)

Der Dienst ist **eine einzelne Python-Datei + Daten** und braucht nur Python 3
(Standardbibliothek, keine Pakete). Er liefert sowohl die Web-App
(`https://<domain>/`) als auch den MCP-Endpunkt (`https://<domain>/mcp`).

## Variante 1: Docker (empfohlen für die Firma)

```bash
cp .env.example .env   # optional: PFLANZEN_MCP_PATH setzen
docker compose up -d --build
```

- Web-App: `http://<server>:8766/`
- MCP-Endpunkt: `http://<server>:8766/mcp` (bzw. geheimer Pfad)
- Daten (Pflanzen-Ergänzungen, Kategorien, Werte, Listen) liegen in
  `./shared_data/` und überleben Updates.

Für ChatGPT braucht es **HTTPS**. Dafür einen Reverse Proxy (Caddy/nginx)
oder Cloudflare Tunnel davor setzen, z.B. mit `deploy/Caddyfile.example`.

## Variante 2: systemd auf server2

```bash
cp deploy/pflanzeninfo.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pflanzeninfo
```

Danach im Cloudflare-Tunnel (Dashboard) eine Route anlegen:
`pflanzeninfo.jasondietrich.de` → `http://localhost:8766` (bzw. Host-Gateway,
je nach Tunnel-Setup).

## Geheimer MCP-Pfad (Zugriffsschutz ohne Login)

ChatGPT unterstützt bei Custom-MCP-Servern kein statisches Bearer-Token, sondern
nur „No authentication“ oder OAuth. Für den einfachen Betrieb nutzen wir einen
**schwer erratbaren Pfad** als Zugriffsschutz:

```bash
# Zufallswert erzeugen
openssl rand -hex 16
# z.B. PFLANZEN_MCP_PATH=/mcp/9f3c... (in .env oder Service-Datei setzen)
```

Die URL `https://<domain>/mcp/<zufallswert>` ist dann der „Schlüssel“ zum
MCP-Server. Wer sie kennt, kann Daten ändern – deshalb nicht öffentlich posten.
Für Clients mit Header-Unterstützung gibt es zusätzlich `--auth-token` bzw.
`PFLANZEN_AUTH_TOKEN`.

## Update (Code-Änderungen kommen über GitHub)

```bash
git pull
docker compose up -d --build   # oder: systemctl --user restart pflanzeninfo
```

Die Laufzeitdaten (ergänzte Pflanzen, Kategorien, Werte, Listen) liegen in
`./shared_data/` bzw. `data/shared_state.json` und sind **nicht** im Git –
Code-Updates überschreiben also keine Daten. Auf Windows-Rechnern erledigt
`update.vbs` das `git pull` inkl. automatischer `safe.directory`-Korrektur
(z.B. bei Netzlaufwerk `H:`).
