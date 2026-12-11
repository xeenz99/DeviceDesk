@echo off
title Creazione installer DeviceDesk
cd /d "%~dp0"
echo.
echo  [1/3] Installo i componenti (solo la prima volta)...
python -m pip install --upgrade -r requisiti.txt || goto errore
echo  Componente iPhone (facoltativo)...
python -m pip install --upgrade pymobiledevice3 || echo  ATTENZIONE: componente iPhone non installato, il resto funziona.

echo.
echo  [2/3] Creo il programma...
python -m PyInstaller --noconfirm --onedir --windowed --name DeviceDesk --icon devicedesk.ico ^
  --add-data "devicedesk.ico;." --collect-data customtkinter --collect-all pillow_heif ^
  --collect-all pymobiledevice3 DeviceDesk.py || goto errore

echo.
echo  [3/3] Creo l'installer...
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist %ISCC% (
  echo  Installo Inno Setup...
  winget install -e --id JRSoftware.InnoSetup --silent --accept-package-agreements --accept-source-agreements
  set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
  if not exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
)
%ISCC% installer\DeviceDesk.iss || goto errore

echo.
echo  FATTO: l'installer e' in  dist\DeviceDesk_Setup_1.0.exe
explorer dist
pause
exit /b 0
:errore
echo.
echo  Qualcosa e' andato storto. Mandami il testo qui sopra.
pause
exit /b 1
