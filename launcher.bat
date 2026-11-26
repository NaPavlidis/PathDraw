@echo off
rem Abre o Trace-Draw com console (para ver mensagens de erro). O normal e o atalho, sem console.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 launcher.py %*
) else (
    python launcher.py %*
)
if errorlevel 1 pause
