@echo off
cd /d "%~dp0"
title Servidor de Talento Humano - no cerrar
if exist python\python.exe (set "PY=python\python.exe") else (set "PY=entorno\Scripts\python.exe")
"%PY%" app.py servir
pause
