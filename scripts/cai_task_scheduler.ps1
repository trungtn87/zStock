# Cài tác vụ Windows: chạy bộ theo dõi giá mỗi 5 phút, 9:00-15:00, thứ Hai-thứ Sáu.
# Chạy tay một lần (PowerShell thường, không cần quyền Admin). Gỡ: Unregister-ScheduledTask -TaskName 'Z Stock theo doi gia'
$ErrorActionPreference = 'Stop'
$goc = Split-Path -Parent $PSScriptRoot
$py = Join-Path $goc '.venv\Scripts\python.exe'
$action = New-ScheduledTaskAction -Execute $py -Argument '-I -m zstock.theo_doi' -WorkingDirectory $goc
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 9:00
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At 9:00 -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Hours 6)).Repetition
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'Z Stock theo doi gia' -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host 'Đã cài. Bộ theo dõi tự bỏ qua ngoài giờ giao dịch.'
