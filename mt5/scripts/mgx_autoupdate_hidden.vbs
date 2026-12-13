' Runs the MGX auto-updater with no console window flash.
Set sh = CreateObject("WScript.Shell")
rc = sh.Run("powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File ""C:\Users\MOLLAZEHI\mgx_autoupdate\mgx_autoupdate.ps1""", 0, True)
WScript.Quit rc
