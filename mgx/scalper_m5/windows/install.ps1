# One-time install of the two scheduled tasks (hidden, current user). Does not start or touch MT5.
$root = 'C:\Users\MOLLAZEHI\mgx_scalper_shadow'
$vbs  = Join-Path $root 'run_hidden.vbs'
$user = 'MOLLAZEHI'
$settings = New-ScheduledTaskSettingsSet -Hidden -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$a1 = New-ScheduledTaskAction -Execute 'C:\Windows\System32\wscript.exe' -Argument ('//B //Nologo "{0}" "{1}"' -f $vbs, (Join-Path $root 'run_shadow.ps1')) -WorkingDirectory $root
$a2 = New-ScheduledTaskAction -Execute 'C:\Windows\System32\wscript.exe' -Argument ('//B //Nologo "{0}" "{1}"' -f $vbs, (Join-Path $root 'watchdog.ps1')) -WorkingDirectory $root
$t1 = New-ScheduledTaskTrigger -AtLogOn -User $user
$t2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 10) -RepetitionDuration (New-TimeSpan -Days 3650)
Register-ScheduledTask -TaskName 'MGX Scalper Shadow' -Action $a1 -Trigger $t1 -Settings $settings -Principal $principal -Force | Out-Null
Register-ScheduledTask -TaskName 'MGX Scalper Shadow Watchdog' -Action $a2 -Trigger $t2 -Settings $settings -Principal $principal -Force | Out-Null
Get-ScheduledTask -TaskName 'MGX Scalper Shadow*' | Select-Object TaskName, State | Format-Table -AutoSize
