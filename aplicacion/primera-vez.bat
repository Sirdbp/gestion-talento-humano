@echo off
rem Lo abre el instalador: crea las cuentas y muestra sus claves temporales.
cd /d "%~dp0"
title Claves temporales - anotalas antes de cerrar
"python\python.exe" app.py preparar
echo.
echo Anota las claves antes de cerrar esta ventana. No quedan guardadas en ningun archivo.
pause
