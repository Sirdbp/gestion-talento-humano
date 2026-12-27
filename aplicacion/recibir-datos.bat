@echo off
rem Pone en este servidor los datos preparados en otro.
cd /d "%~dp0"
title Recibir los datos de otro servidor
if exist python\python.exe (set "PY=python\python.exe") else (set "PY=entorno\Scripts\python.exe")
"%PY%" app.py recibir
pause
