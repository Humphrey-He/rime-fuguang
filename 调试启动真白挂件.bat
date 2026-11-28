@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在以调试模式启动真白挂件（按 Ctrl+C 退出）...
python overlay.py --debug
pause
