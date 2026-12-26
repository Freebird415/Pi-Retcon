@echo off
chcp 65001 >nul
cd /d "%~dp0"
title pi session 编辑器

where python >nul 2>nul
if not errorlevel 1 (
    python session_editor.py
    goto done
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 session_editor.py
    goto done
)
echo 未找到 Python 3，请确认已安装 Python 并加入 PATH。
pause
exit /b 1

:done
if errorlevel 1 pause
