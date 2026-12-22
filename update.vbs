' PflanzenInfo aktualisieren
' Führt "git pull" aus, um die neueste Version zu laden.
' Doppelklick reicht. Bei Git-Fehler "dubious ownership" wird die
' Ausnahme (safe.directory) automatisch eingetragen und erneut versucht.

Set WshShell = CreateObject("WScript.Shell")
Set Fso = CreateObject("Scripting.FileSystemObject")

' Pfad zum Ordner dieser Datei
appDir = Fso.GetParentFolderName(WScript.ScriptFullName)

Function RunCmd(cmd)
    Dim exec, out
    Set exec = WshShell.Exec(cmd)
    out = ""
    Do While Not exec.StdOut.AtEndOfStream
        out = out & exec.StdOut.ReadLine & vbCrLf
    Loop
    Do While exec.Status = 0
        WScript.Sleep 50
    Loop
    RunCmd = out
End Function

Function ExtractSafeDir(output)
    Dim lines, line, p1, p2
    ExtractSafeDir = ""
    lines = Split(output, vbLf)
    For Each line In lines
        If InStr(line, "safe.directory") > 0 Then
            line = Replace(line, vbCr, "")
            p1 = InStr(line, "'")
            If p1 > 0 Then
                p2 = InStrRev(line, "'")
                If p2 > p1 Then
                    ExtractSafeDir = Mid(line, p1 + 1, p2 - p1 - 1)
                    Exit Function
                End If
            End If
            p1 = InStr(line, """")
            If p1 > 0 Then
                p2 = InStrRev(line, """")
                If p2 > p1 Then
                    ExtractSafeDir = Mid(line, p1 + 1, p2 - p1 - 1)
                    Exit Function
                End If
            End If
        End If
    Next
End Function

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
output = RunCmd("cmd /c cd /d """ & appDir & """ && git pull 2>&1")

' Bei "dubious ownership" (z.B. Netzlaufwerk H:) Ausnahme automatisch setzen
If InStr(output, "dubious ownership") > 0 Then
    safeDir = ExtractSafeDir(output)
    If safeDir <> "" Then
        WshShell.Run "cmd /c git config --global --add safe.directory """ & safeDir & """", 0, True
        output = RunCmd("cmd /c cd /d """ & appDir & """ && git pull 2>&1")
    End If
End If

' Ergebnis anzeigen
If InStr(output, "Already up to date") > 0 Or InStr(output, "Already up-to-date") > 0 Then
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
