@echo off
rem Genera una clave temporal desde el servidor, por si se pierde la del Superadministrador.
setlocal
cd /d "%~dp0"
if exist python\python.exe (set "PY=python\python.exe") else (set "PY=entorno\Scripts\python.exe")
set "CUENTA=administrador"
set /p CUENTA=Usuario que necesita clave nueva [administrador]: 
"%PY%" app.py clave "%CUENTA%"
echo.
echo Anota la clave. Al entrar, la aplicacion pedira cambiarla.
pause
