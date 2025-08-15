@echo off
cd /d "%~dp0"

REM Set up environment for virtual environment
if exist ".venv\Scripts\pythonw.exe" (
    REM Add venv Scripts to PATH so snmpget can be found
    set "PATH=%~dp0.venv\Scripts;%PATH%"
    REM Set VIRTUAL_ENV variable
    set "VIRTUAL_ENV=%~dp0.venv"
    REM Run with venv Python
    "%~dp0.venv\Scripts\pythonw.exe" snmp_tray_silent.pyw
) else (
    echo Virtual environment not found at .venv\Scripts\
    echo Please ensure virtual environment is created and activated
    pause
)