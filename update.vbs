' PflanzenInfo aktualisieren
' Führt "git pull" aus, um die neueste Version zu laden.
' Doppelklick reicht.

Set WshShell = CreateObject("WScript.Shell")
Set Fso = CreateObject("Scripting.FileSystemObject")

' Pfad zum Ordner dieser Datei
appDir = Fso.GetParentFolderName(WScript.ScriptFullName)

' Prüfe ob git verfügbar ist
On Error Resume Next
gitExe = WshShell.Exec("cmd /c where git").StdOut.ReadAll
gitExe = Trim(gitExe)
On Error GoTo 0

If gitExe = "" Then
    MsgBox "Git wurde nicht gefunden!" & vbCrLf & vbCrLf & _
           "Bitte installieren Sie Git von https://git-scm.com/download/win" & vbCrLf & _
           "und starten Sie das Update erneut.", _
           vbExclamation, "PflanzenInfo - Git fehlt"
    WScript.Quit(1)
End If

' git pull ausführen (sichtbar, damit der Kunde den Fortschritt sieht)
Set exec = WshShell.Exec("cmd /c cd /d """ & appDir & """ && git pull 2>&1")
output = ""
Do While Not exec.StdOut.AtEndOfStream
    output = output & exec.StdOut.ReadLine & vbCrLf
Loop

' Ergebnis anzeigen
If InStr(output, "Already up to date") > 0 Then
    MsgBox "PflanzenInfo ist bereits auf dem neuesten Stand." & vbCrLf & vbCrLf & _
           "Kein Update notwendig.", vbInformation, "PflanzenInfo - Update"
ElseIf InStr(output, "Updating") > 0 Or InStr(output, "Fast-forward") > 0 Then
    MsgBox "Update erfolgreich!" & vbCrLf & vbCrLf & _
           "PflanzenInfo wurde aktualisiert." & vbCrLf & _
           "Bitte starten Sie die App neu (start.vbs).", _
           vbInformation, "PflanzenInfo - Update"
Else
    MsgBox "Update-Ausgabe:" & vbCrLf & vbCrLf & output, _
           vbInformation, "PflanzenInfo - Update"
End If
