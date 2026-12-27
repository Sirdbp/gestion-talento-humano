@echo off
rem Abre la aplicacion a la red local con conexion cifrada. Pide permiso de administrador.
setlocal
cd /d "%~dp0"
net session >nul 2>&1
if errorlevel 1 (
  echo Windows va a pedir permiso de administrador.
  set "ESTE=%~f0"
  powershell -NoProfile -Command "Start-Process -FilePath $env:ComSpec -ArgumentList ('/c \"\"' + $env:ESTE + '\"\"') -Verb RunAs"
  exit /b
)
if exist python\python.exe (set "PY=python\python.exe") else (set "PY=entorno\Scripts\python.exe")
if not exist "%PY%" (
  echo Primero instala la aplicacion.
  pause & exit /b 1
)
if not exist python\python.exe "%PY%" -m pip install -r requirements-red.txt || goto error
"%PY%" app.py certificado || goto error
rem Este equipo confia en su propio certificado. En los demas se instala con la guia.
certutil -addstore -f Root datos\certificado\instalar-en-los-equipos.crt >nul || goto error
netsh advfirewall firewall delete rule name="Seleccion de personal" >nul 2>&1
netsh advfirewall firewall add rule name="Seleccion de personal" dir=in action=allow protocol=TCP localport=8080,8081 remoteip=localsubnet profile=private,domain || goto error
echo.
echo Listo. Cierra la ventana del servidor si esta abierta y vuelve a abrirla.
pause
exit /b 0
:error
echo.
echo No se completo. Copia el mensaje de arriba para revisarlo.
pause
exit /b 1
