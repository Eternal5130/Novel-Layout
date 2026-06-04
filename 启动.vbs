Dim sh, fso, dir, cmd
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
cmd = Chr(34) & dir & "\.venv\Scripts\pythonw.exe" & Chr(34) & " " & Chr(34) & dir & "\main.py" & Chr(34)
sh.Run cmd, 0, False
