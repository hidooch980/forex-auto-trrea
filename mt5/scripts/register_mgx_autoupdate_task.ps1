$ErrorActionPreference='Stop'
$name='MGX EA AutoUpdate'
$action = New-ScheduledTaskAction -Execute "$env:WINDIR\System32\wscript.exe" -Argument '//B //Nologo "C:\Users\MOLLAZEHI\mgx_autoupdate\run_hidden.vbs"' -WorkingDirectory 'C:\Users\MOLLAZEHI\mgx_autoupdate'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 10)
$settings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 8)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Checks every 10 minutes for a new official MGX EX5 build (main, hash-verified) and installs it. Never closes MT5.' -Force | Out-Null
$t = Get-ScheduledTask -TaskName $name
"registered: " + $t.TaskName + " state=" + $t.State + " user=" + $t.Principal.UserId + " logon=" + $t.Principal.LogonType + " runlevel=" + $t.Principal.RunLevel + " hidden=" + $t.Settings.Hidden
$tr = $t.Triggers[0]
"trigger: start=" + $tr.StartBoundary + " interval=" + $tr.Repetition.Interval + " duration='" + $tr.Repetition.Duration + "'"
"action: " + $t.Actions[0].Execute + " " + $t.Actions[0].Arguments
Get-ScheduledTaskInfo -TaskName $name | Select-Object NextRunTime | Format-List | Out-String
