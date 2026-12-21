' PflanzenInfo starten
' Startet einen lokalen Webserver und öffnet die App im Browser.
' Keine Konsole sichtbar — funktioniert per Doppelklick.

Set WshShell = CreateObject("WScript.Shell")
Set Fso = CreateObject("Scripting.FileSystemObject")

' Pfad zum Ordner dieser Datei
appDir = Fso.GetParentFolderName(WScript.ScriptFullName)

' Prüfe ob Python verfügbar ist
On Error Resume Next
pythonExe = WshShell.Exec("cmd /c where python").StdOut.ReadAll
pythonExe = Trim(pythonExe)
On Error GoTo 0

If pythonExe = "" Then
    ' Versuche py Launcher
    On Error Resume Next
    pythonExe = WshShell.Exec("cmd /c where py").StdOut.ReadAll
    pythonExe = Trim(pythonExe)
    On Error GoTo 0
End If

If pythonExe = "" Then
    MsgBox "Python wurde nicht gefunden!" & vbCrLf & vbCrLf & _
           "Bitte installieren Sie Python von https://www.python.org/downloads/" & vbCrLf & _
           "Wählen Sie bei der Installation ""Add Python to PATH""." & vbCrLf & vbCrLf & _
           "Starten Sie danach PflanzenInfo erneut.", _
           vbExclamation, "PflanzenInfo - Python fehlt"
    WScript.Quit(1)
End If

' Erste Zeile von where nehmen (falls mehrere Python-Installationen)
If InStr(pythonExe, vbCrLf) > 0 Then
    pythonExe = Left(pythonExe, InStr(pythonExe, vbCrLf) - 1)
End If
pythonExe = Trim(pythonExe)

' Prüfe ob py Launcher (dann brauchen wir -3 Flag)
usePy = (InStr(pythonExe, "\py.exe") > 0) Or (InStr(pythonExe, "/py") > 0)

' Starte Webserver im Hintergrund (verstecktes Fenster)
If usePy Then
    WshShell.Run "cmd /c py -3 -m http.server 8765 --directory """ & appDir & """", 0, False
Else
    WshShell.Run "cmd /c """ & pythonExe & """ -m http.server 8765 --directory """ & appDir & """", 0, False
End If

' Falls noch keine KI-Liste existiert, leere anlegen (damit "KI-Liste laden"
' mit einer klaren Meldung statt eines 404-Fehlers startet)
kiListe = appDir & "\data\ki_liste.json"
If Not Fso.FileExists(kiListe) Then
    If Fso.FolderExists(appDir & "\data") Then
        On Error Resume Next
        Set f = Fso.CreateTextFile(kiListe, True, True)
        f.Write "{""updatedAt"": null, ""items"": []}" & vbCrLf
        f.Close
        On Error GoTo 0
    End If
End If

' Warte kurz bis der Server hochgefahren ist
WScript.Sleep 1500

' Öffne Browser
WshShell.Run "http://localhost:8765/"
