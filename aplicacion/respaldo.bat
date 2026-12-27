@echo off
rem Uso: respaldo.bat [carpeta]   Sin carpeta, guarda en "respaldos".
cd /d "%~dp0"
if exist python\python.exe (set "PY=python\python.exe") else (set "PY=entorno\Scripts\python.exe")
if "%~1"=="" ("%PY%" app.py respaldo respaldos & pause) else ("%PY%" app.py respaldo "%~1")
