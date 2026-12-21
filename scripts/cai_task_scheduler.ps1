# Cài tác vụ Windows cho Z Stock (KHÔNG tự động chạy — Owner chạy tay khi muốn bật).
# Luôn đặt ZSTOCK_PROVIDER=ssi để tránh chạy nhầm bằng dữ liệu giả.
# - Tác vụ 1 ("Z Stock theo doi gia"): cảnh báo giá thủ công mỗi 5 phút, 9:00-15:00, T2-T6.
# - Tác vụ 2 ("Z Stock quy tac ky thuat"): khung quy tắc kỹ thuật trên 2 danh sách (nắm giữ / theo dõi)
#   3 lần/ngày lúc 11:00, 14:15, 15:10, T2-T6 (KHÔNG quét VN100).
# Gỡ:
#   Unregister-ScheduledTask -TaskName 'Z Stock theo doi gia'
#   Unregister-ScheduledTask -TaskName 'Z Stock quy tac ky thuat'
$ErrorActionPreference = 'Stop'
$goc = Split-Path -Parent $PSScriptRoot
$py = Join-Path $goc '.venv\Scripts\python.exe'
$ps = (Get-Command powershell.exe).Source

# 1. Cảnh báo giá thủ công (5 phút/lần, 9:00-15:00 T2-T6)
$cmdGia = "`$env:ZSTOCK_PROVIDER='ssi'; & '$py' -I -m zstock.theo_doi"
$actionGia = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -WindowStyle Hidden -Command `"$cmdGia`"" -WorkingDirectory $goc
$triggerGia = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 9:00
$triggerGia.Repetition = (New-ScheduledTaskTrigger -Once -At 9:00 -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Hours 6)).Repetition
$settingsGia = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'Z Stock theo doi gia' -Action $actionGia -Trigger $triggerGia -Settings $settingsGia -Force | Out-Null

# 2. Quy tắc kỹ thuật (3 lần/ngày: 11:00, 14:15, 15:10, T2-T6; mặc định chưa bật quy tắc nào)
$cmdQt = "`$env:ZSTOCK_PROVIDER='ssi'; & '$py' -I -m zstock.theo_doi --quy-tac"
$actionQt = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -WindowStyle Hidden -Command `"$cmdQt`"" -WorkingDirectory $goc
$triggersQt = @(
    (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 11:00),
    (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 14:15),
    (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 15:10)
)
$settingsQt = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 3) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'Z Stock quy tac ky thuat' -Action $actionQt -Trigger $triggersQt -Settings $settingsQt -Force | Out-Null

Write-Host 'Đã cài 2 tác vụ (ZSTOCK_PROVIDER=ssi): cảnh báo giá 5p/lần và quy tắc 11:00/14:15/15:10.'
