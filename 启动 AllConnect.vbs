Option Explicit
Dim shell, fs, base, pythonw, app
Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
base = fs.GetParentFolderName(WScript.ScriptFullName)
pythonw = base & "\.venv\Scripts\pythonw.exe"
app = base & "\allconnect.py"

If Not fs.FileExists(pythonw) Then
    MsgBox "Please run the dependency installer first.", 48, "AllConnect"
    WScript.Quit 1
End If

shell.CurrentDirectory = base
shell.Run Chr(34) & pythonw & Chr(34) & " " & Chr(34) & app & Chr(34), 0, False
