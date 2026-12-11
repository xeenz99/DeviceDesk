@echo off
title DeviceDesk
cd /d "%~dp0"
echo Controllo i componenti (solo la prima volta ci mette un po')...
python -m pip install --quiet --upgrade -r requisiti.txt
python -m pip install --quiet --upgrade pymobiledevice3 2>nul
start "" pythonw DeviceDesk.py
