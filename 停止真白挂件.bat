@echo off
chcp 65001 >nul
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*weasel-mashiro-skin*overlay.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo 已停止小狼毫皮肤挂件进程。
timeout /t 2 >nul
