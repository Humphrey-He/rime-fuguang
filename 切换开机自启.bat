@echo off
chcp 65001 >nul
set "REG_KEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
set "REG_NAME=WeaselSkinStudioOverlay"

reg query "%REG_KEY%" /v "%REG_NAME%" >nul 2>&1
if %errorlevel% equ 0 (
    reg delete "%REG_KEY%" /v "%REG_NAME%" /f >nul
    echo [OK] 已关闭「小狼毫皮肤挂件」开机自动启动。
) else (
    for /f "delims=" %%P in ('where pythonw.exe') do (
        set "PYW=%%P"
        goto :found
    )
    :found
    reg add "%REG_KEY%" /v "%REG_NAME%" /t REG_SZ /d "\"%PYW%\" \"%~dp0overlay.py\"" /f >nul
    echo [OK] 已开启「小狼毫皮肤挂件」开机随系统与小狼毫联动自动启动！
)
pause
