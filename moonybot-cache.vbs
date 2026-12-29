' Lance MoonyBot en arriere-plan, sans fenetre (utilise au demarrage de Windows).
Set fso = CreateObject("Scripting.FileSystemObject")
dossier = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = dossier
q = Chr(34)
sh.Run "cmd /c " & q & q & dossier & "\lancer-moonybot.bat" & q & " > " & q & dossier & "\logs\console.log" & q & " 2>&1" & q, 0, False
