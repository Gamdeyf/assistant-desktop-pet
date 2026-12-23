' 隐藏窗口启动源码版桌宠(无控制台)。双击本文件即可运行。
' 优先使用项目自带 env\pythonw.exe,没有则退回 PATH 中的 pythonw。
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
pyw = root & "\env\pythonw.exe"
If Not fso.FileExists(pyw) Then pyw = "pythonw"
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = root
shell.Run Chr(34) & pyw & Chr(34) & " " & Chr(34) & root & "\run.py" & Chr(34), 0, False
