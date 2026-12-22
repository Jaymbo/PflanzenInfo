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

## 5. Listen-Optionen, Quellenlinks & Kontrolle

**Neue Liste mit Verhalten für fehlende/spätere Pflanzen**
```
Lege eine Liste "Alle Arten" an, die automatisch alle Pflanzen der Datenbank
enthält (auch später hinzugefügte).
```
Optionen beim Anlegen: `mode="manual"` (nur eingetragene Pflanzen) oder
`mode="all"` (alle Pflanzen der Datenbank – automatisch inklusive später neu
hinzugefügter Pflanzen). Alte Listen lassen sich wieder löschen (ChatGPT:
„Lösche die Liste …“) oder in der Web-App über das Papierkorb-Symbol neben der
Listen-Auswahl.

**Werte mit Link zur PDF und Seitenzahl**
```
Trage die Rote Liste 2022 aus dem PDF ein und verlinke jede Einstufung mit
der PDF-Quelle und der Seitenzahl.
```
ChatGPT speichert dann pro Wert `url`/`page` mit; in der Tabelle ist der Wert
anklickbar und führt direkt zur PDF-Seite.

**Rote Liste aktualisieren**
```
Aktualisiere die Kategorie "Rote Liste AT (Schratt-Ehrendorfer 2022)" komplett
aus dem angehängten PDF (alte Werte ersetzen).
```
Dafür gibt es `replace_all=true` in `pflanzen_set_values`.

**Verlässlichkeit prüfen**
```
Prüfe, ob alle Arten aus dem PDF in der Kategorie "Rote Liste AT 2022"
einen Wert haben, und zeig mir fehlende oder abweichende Einträge.
```
Dafür gibt es `pflanzen_check_values` (erwartete Liste abgleichen) und
`pflanzen_get_missing_values` (Pflanzen ohne Wert auflisten).

**Listen gegen die Datenbank prüfen**
```
Prüfe alle Listen, ob jede enthaltene Pflanze noch in der Datenbank existiert.
```
Dafür gibt es `pflanzen_validate_lists` (meldet fehlende und doppelte Einträge).

**Fehlende Werte erklären**
Beim Anlegen einer Kategorie kann festgelegt werden, was angezeigt wird, wenn
eine Pflanze nicht im Dokument steht:
```
Lege die Kategorie "Rote Liste AT 2017" an; wenn eine Art nicht im PDF steht,
zeige "?" mit dem Hinweis "Nicht im Dokument vorhanden (nicht gefährdet oder
nicht bewertet)".
```
Dafür gibt es `missing_policy` bei `pflanzen_add_category`:
- `unknown` → „?“ + „Nicht im Dokument vorhanden – unbekannt“
- `not_endangered` → „nicht gefährdet“ + Hinweis
- `custom` → eigene `missing_label`/`missing_note`

Das gilt auch für später neu hinzugefügte Pflanzen (auch nachträglich mit
`update_existing=true` für bestehende Kategorien).
In der Tabelle sind Werte und Fehlanzeigen mit der Quelle verlinkt
(bei eigenen Werten direkt zur PDF-Seite, z.B. `...pdf#page=12`).

**Wünsche & Fehler melden (Programm entwickelt sich weiter)**
Wenn du dir etwas wünschst, das mit den vorhandenen Funktionen nicht geht
(z. B. neuer Export, neue Datenquelle, andere Darstellung), sag es ChatGPT
einfach – z. B.:
```
Ich hätte gern einen Excel-Export mit allen Listen. Bitte melde das als
Feature-Wunsch.
```
ChatGPT nutzt dafür `pflanzen_report_problem` (`kind="feature"` für Wünsche,
`kind="problem"` für Fehler). Die Meldung landet bei der Entwicklung und wird
automatisch bearbeitet. Alternativ gibt es in der Web-App unten rechts den
Button **„🐞 Problem / Wunsch melden“**.

**Tabelle manuell bearbeiten (Web-App)**
In der Ergebnistabelle kann jede Zelle angeklickt und bearbeitet werden. Man kann
einen Wert ändern, einen Link zur Quelle und eine Seitenzahl hinterlegen, den
Nachweis-Status setzen („Mit Quelle belegt“, „Manueller Eintrag“, „Unsicher“)
oder einen manuellen Eintrag wieder entfernen. Farben in der Tabelle:
grün = mit Quelle belegt, blau = manueller Eintrag, orange = unsicher.
Alle Änderungen werden als gemeinsame Werte gespeichert.

**Foto / handschriftliche Notizen → Liste → Excel (Biotoptypen)**
1. Foto des Zettels in ChatGPT hochladen und schreiben:
```
Lies die Pflanzenarten von diesem Foto, übersetze die Kürzel in vollständige
wissenschaftliche Namen und lege eine neue Liste "Axamer Lizum" an. Ordne die
Arten nach Biotoptyp zu (z. B. "Biotoptyp 1 Wald", "Biotoptyp 2
Zwergstrauchheide") und melde mir unklare oder nicht gefundene Einträge.
```
2. ChatGPT nutzt `pflanzen_add_entries` (jeder Eintrag mit `raw` = Kürzel,
`name` = wissenschaftlicher Name, `biotoptyp` = Biotoptyp). Unklare Einträge
werden zurückgemeldet und mit `pflanzen_search` geklärt.
3. In der Web-App die Liste auswählen, auf **Liste laden** klicken und über das
Lupen-Symbol neben der Listenauswahl die **Listenprüfung** öffnen: falsche
Pflanzen ersetzen, Einträge entfernen, Biotoptyp ändern oder Pflanzen
hinzufügen.
4. Ein **Spaltenprofil** wählen (z. B. „Tirol“, „Vorarlberg“, „Salzburg“,
„Kärnten“, „Österreich“) oder Spalten händisch anhaken. Profile lassen sich
über die Profil-Leiste speichern und sind für alle Nutzer sichtbar
(`pflanzen_profile_save`, `pflanzen_profile_list`).
5. Auf **Excel** klicken (oder ChatGPT `pflanzen_export_excel` aufrufen lassen).
   Hat die Liste Biotoptypen, enthält die Excel-Datei **ein Tabellenblatt pro
   Biotoptyp**; sonst ein Blatt „Artenliste“. Der Download-Link wird von
   `pflanzen_export_excel` zurückgegeben.

**Regionen-Kategorien (bereits angelegt)**
- `ffhArt` – FFH-Art (Anhang IV), fehlend = keine FFH-Art
- `schutzTirol`, `roteListeTirolNord`, `roteListeTirolOst`
- `roteListeVbg2016`, `schutzVorarlberg`
- `schutzSalzburg`, `schutzKaernten`
Die Werte werden nach und nach aus den Quellen-Dokumenten befüllt
(`pflanzen_set_values` mit `url`/`page`).

**Online-Datenquellen (importiert mit `import_online_data.py`)**
- Rote Liste Österreich 2022 (Schratt-Ehrendorfer et al., Stapfia 114) – Basis-Datenbank
- Rote Liste Tirol 2023 (Pagitz et al., Excel des Landes Tirol, Nord-/Osttirol getrennt)
- Rote Liste Vorarlberg 2016 (Amann, Vorarlberger Naturschutzrat)
- FFH-Richtlinie: Arten der Anhänge II/IV/V in Österreich (Umweltbundesamt, Stand 2025)
- Tiroler Naturschutzverordnung 2006 (RIS, Anlagen 1–3)
- Naturschutzverordnung Vorarlberg § 3 (RIS)
- Salzburger Pflanzen- und Tierarten-Schutzverordnung 2017, Anlage 1 (RIS)
- Kärntner Pflanzenartenschutzverordnung, Anlagen I–III (RIS)
- Biotoptypen Salzburg: Biotopkartierung Salzburg – Revision, Biotoptypen-Steckbriefe 2022
  (charakteristische Pflanzenarten je Biotoptyp, Kategorie `biotoptypSalzburg`)
Alle Werte sind mit Quellenlink und – bei PDFs – Seitenzahl hinterlegt.
