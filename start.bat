@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PI_RETCON_ARGS=%*"
where python >nul 2>nul
if errorlevel 1 goto try_py
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 goto try_py
python -c "import pi_retcon.server" >nul 2>nul
if errorlevel 1 goto python_import_failed
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw -m pi_retcon %*
  if errorlevel 1 goto launch_failed
  goto done
)
powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -WindowStyle Hidden -FilePath 'python' -ArgumentList (('-m pi_retcon ' + $env:PI_RETCON_ARGS).Trim())"
if errorlevel 1 goto launch_failed
goto done

:try_py
where py >nul 2>nul
if errorlevel 1 goto no_python
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 goto python_too_old
py -3 -c "import pi_retcon.server" >nul 2>nul
if errorlevel 1 goto py_import_failed
where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 -m pi_retcon %*
  if errorlevel 1 goto launch_failed
  goto done
)
powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -WindowStyle Hidden -FilePath 'py' -ArgumentList (('-3 -m pi_retcon ' + $env:PI_RETCON_ARGS).Trim())"
if errorlevel 1 goto launch_failed
goto done

:python_too_old
echo Python 3.11 or newer is required.
pause
popd
exit /b 1

:python_import_failed
echo Pi-Retcon could not start:
python -c "import pi_retcon.server"
pause
popd
exit /b 1

:py_import_failed
echo Pi-Retcon could not start:
py -3 -c "import pi_retcon.server"
pause
popd
exit /b 1

:launch_failed
echo Could not launch Pi-Retcon.
pause
popd
exit /b 1

:no_python
echo Python 3.11 or newer is required. Install Python and add it to PATH.
pause
popd
exit /b 1

:done
popd
exit /b 0
