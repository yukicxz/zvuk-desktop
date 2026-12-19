Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")
appDir = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = appDir
electronExe = appDir & "\node_modules\electron\dist\electron.exe"
WshShell.Run """" & electronExe & """ .", 1, False
