@echo off
rem Abre Surco en Windows. Necesita Python 3.9 o más reciente (python.org o Microsoft Store).
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw surco.py %*) || (start "" python surco.py %*)
