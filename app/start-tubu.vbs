Set sh = CreateObject("WScript.Shell")
p = WScript.ScriptFullName
root = Left(p, InStrRev(p, "\"))
extra = ""
If WScript.Arguments.Count > 0 Then
  If LCase(WScript.Arguments(0)) = "hidden" Then extra = " -Hidden"
End If
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & root & "start-tubu.ps1""" & extra, 0, False
