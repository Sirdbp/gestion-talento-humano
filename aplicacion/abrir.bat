@echo off
cd /d "%~dp0"
if exist python\python.exe (set "PY=python\python.exe") else (set "PY=entorno\Scripts\python.exe")
"%PY%" app.py abrir || pause
