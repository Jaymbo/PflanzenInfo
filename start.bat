@echo off
REM PflanzenInfo starten - lokaler Webserver + Browser
REM Konsole bleibt offen; zum Beenden: Strg+C oder Fenster schließen

cd /d "%~dp0"

echo.
echo  ===============================================
echo   PflanzenInfo - Oesterreichische Pflanzenrecherche
echo  ===============================================
echo.
echo  Der Webserver wird gestartet...
echo  Die App oeffnet sich automatisch im Browser.
echo.
echo  Zum Beenden: Dieses Fenster schließen oder Strg+C.
echo.

REM Browser nach 1.5 Sekunden oeffnen
start /b cmd /c "timeout /t 2 /nobreak >nul && start http://localhost:8765/"

REM Webserver starten
python -m http.server 8765 || py -3 -m http.server 8765
