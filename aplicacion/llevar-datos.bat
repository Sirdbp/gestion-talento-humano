@echo off
rem Prepara los datos, cifrados, para otro servidor.
cd /d "%~dp0"
title Llevar los datos a otro servidor
if exist python\python.exe (set "PY=python\python.exe") else (set "PY=entorno\Scripts\python.exe")
echo Esto prepara los datos para llevarlos a otro servidor.
echo Al terminar, la aplicacion ya no se abrira en este equipo.
echo.
choice /c SN /m "Quieres seguir"
if errorlevel 2 exit /b
"%PY%" app.py empacar
pause
