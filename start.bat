@echo off
setlocal
pushd "%~dp0" || exit /b 1
where python >nul 2>nul
if errorlevel 1 goto use_launcher
python -m pi_session_editor %*
goto done

:use_launcher
where py >nul 2>nul
if errorlevel 1 goto no_python
py -3 -m pi_session_editor %*
goto done

:no_python
echo Python 3.11 or newer is required. Install Python and add it to PATH.
pause
popd
exit /b 1

:done
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
