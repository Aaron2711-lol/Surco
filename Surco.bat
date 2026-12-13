@echo off
rem Abre Surco desde el código en Windows. Necesita Python 3.9 o más reciente.
rem Si no quieres instalar Python, usa Surco-windows-x64.exe (ver README).
setlocal
chcp 65001 >nul
cd /d "%~dp0"

if not exist "surco.py" (
  echo.
  echo  No encuentro surco.py junto a este archivo.
  echo  Si lo abriste desde dentro del ZIP, primero haz clic derecho en el ZIP,
  echo  "Extraer todo...", y abre Surco.bat desde la carpeta extraída.
  echo.
  pause
  exit /b 1
)

set "CHECK=import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"

rem 1) El lanzador "py" que instala python.org (funciona aunque Python no esté en el PATH).
py -3 -c "%CHECK%" >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 surco.py %*
  goto abierto
)

rem 2) "python" en el PATH (python.org con "Add to PATH" o la Microsoft Store).
rem    Si Python no está instalado, Windows 11 trae un "python" falso que solo abre la Store: esta prueba lo descarta.
python -c "%CHECK%" >nul 2>nul
if not errorlevel 1 (
  where pythonw >nul 2>nul && (start "" pythonw surco.py %*) || (start "" /min python surco.py %*)
  goto abierto
)

echo.
echo  No encontré Python 3.9 o más reciente en esta computadora.
echo.
echo  Lo más fácil es no usar Python: descarga Surco-windows-x64.exe y ábrelo.
echo  Voy a abrir la página de descarga.
echo.
echo  Si prefieres usar el código, instala Python desde https://www.python.org/downloads/
echo  y vuelve a abrir Surco.bat.
echo.
pause
start "" "https://github.com/Aaron2711-lol/Surco/releases/latest"
exit /b 1

:abierto
echo.
echo  Abriendo Surco... la primera vez te pregunta dónde está tu música.
echo  Si en unos segundos no aparece ninguna ventana, el error queda en:
echo  %APPDATA%\Surco\surco.log
timeout /t 5 >nul
exit /b 0
