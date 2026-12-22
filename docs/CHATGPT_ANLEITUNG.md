# 🌿 PflanzenInfo in ChatGPT einbinden (Kurzanleitung)

PflanzenInfo ist ein **gemeinsamer MCP-Server**: Deine Schwester und ihre
Kolleg:innen können Pflanzen nachschlagen, Listen anlegen und die Datenbank
erweitern (neue Pflanzen, neue Kategorien/Spalten, neue Listen). **Alle
Änderungen sind sofort für alle Nutzer sichtbar.**

Du brauchst dafür nichts zu installieren – nur einen Link in ChatGPT eintragen.

## 1. Einmalig in ChatGPT hinzufügen

1. ChatGPT öffnen (Browser oder Desktop-App) und einloggen.
2. Einstellungen öffnen → **Connectors / Apps** → **Erweitert** bzw.
   **Entwicklermodus** (engl. *Developer mode*) aktivieren.
   Alternativ direkt: <https://chatgpt.com/plugins> → **+** →
   **Add custom MCP server**.
3. Eintragen:
   - **Name:** `PflanzenInfo`
   - **Server-URL:** `https://<eure-domain>/mcp` (bzw. der geheime Link, den
     ihr vom Admin bekommt, z.B. `https://pflanzeninfo.example.de/mcp/<geheim>`)
   - **Authentifizierung:** **Keine** (*No authentication*) – der geheime Link
     ist der Zugriffsschutz.
4. Speichern/Erstellen. In einem Chat den Server mit `@PflanzenInfo` auswählen
   oder einfach schreiben: *„Nutze PflanzenInfo …“*.

> **Hinweis für Admins:** Der Server muss per HTTPS erreichbar sein. Einrichtung
> auf einem eigenen Server (Docker/Cloudflare/Caddy) steht in
> [`deploy/README.md`](../deploy/README.md).

## 2. Was du in ChatGPT sagen kannst

**Pflanzen suchen / Infos holen**
```
Suche Prunus avium und zeig mir die Roten-Liste-Einstufung.
```

**Pflanzen zu einer Liste hinzufügen**
```
Trage folgende Pflanzen in die Liste "Garten" ein:
1. Corylus avellana
2. Rotbuche
3. Prunus avium
```
Bei mehrdeutigen Namen (z.B. „Acer“) fragt ChatGPT nach, statt zu raten.

**Neue Liste anlegen**
```
Lege eine neue Liste "Projekt Renaturierung 2027" an und füge
Corylus avellana, Quercus robur und Urtica dioica hinzu.
```

**Neue Kategorie/Spalte anlegen (z.B. aus einem PDF)**
```
Lege die Kategorie "Rote Liste AT 2017" an (Gruppe "Schutz & Gefährdung",
Quelle: Rote Liste Österreich 2017). Hier ist das PDF – trage die
Gefährdungskategorien für die Arten ein.
```
ChatGPT liest das angehängte PDF, legt die Kategorie an und trägt die Werte
für die passenden Pflanzen ein. Die neue Spalte erscheint bei allen Nutzern
in der Web-App.

**Neue Pflanze ergänzen**
```
Füge die Pflanze "Testus botanicus" (Deutscher Name "Testpflanze",
Familie "Testaceae") zur Datenbank hinzu.
```

**Kontrolle**
```
Zeig mir alle Listen und wie viele Pflanzen jeweils drin sind.
```

## 3. Web-App öffnen

Die Web-App läuft unter derselben Adresse ohne `/mcp`, z.B.
`https://<eure-domain>/`. Dort:
- Liste in der Auswahlbox oben rechts wählen → **🤖 Liste laden**
- Neue Kategorien erscheinen automatisch in der Spaltenliste rechts
- Tabelle wie gewohnt nach Word kopieren

## 4. Gut zu wissen

- **Alles ist gemeinsam:** Wer eine Pflanze, Kategorie oder Liste anlegt oder
  ändert, ändert es für alle. Bitte vorher kurz absprechen.
- **Kategorien zuerst anlegen, dann Werte eintragen** – ChatGPT macht das
  automatisch, wenn man es in einem Satz sagt.
- **PDFs** werden von ChatGPT gelesen; der MCP-Server bekommt nur die fertigen
  Werte (kein PDF-Upload nötig).
- **Löschen** erfordert immer eine Bestätigung (`confirm=true`).
- **Keine Passwörter/Secrets** in Chats schreiben; der geheime MCP-Link sollte
  nicht öffentlich geteilt werden.
