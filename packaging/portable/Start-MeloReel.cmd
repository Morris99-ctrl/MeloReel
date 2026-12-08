@echo off
setlocal
set "MELOREEL_DATA_DIR=%~dp0Data"
start "" "%~dp0MeloReel.exe" %*
exit /b 0
