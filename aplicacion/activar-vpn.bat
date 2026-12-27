@echo off
rem Abre la aplicacion a la VPN de NetBird, en el puerto 8443. Pide permiso de administrador.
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
set "NB=%ProgramFiles%\NetBird\netbird.exe"
if not exist "%NB%" (
  echo Primero instala NetBird y conectalo.
  pause & exit /b 1
)
set "IPVPN="
"%NB%" status --json > "%TEMP%\talento-vpn.json" || goto error
"%PY%" app.py vpn < "%TEMP%\talento-vpn.json" > "%TEMP%\talento-vpn.txt" || goto error
set /p IPVPN=<"%TEMP%\talento-vpn.txt"
del "%TEMP%\talento-vpn.json" "%TEMP%\talento-vpn.txt"
if not defined IPVPN goto error
netsh advfirewall firewall delete rule name="Seleccion de personal VPN" >nul 2>&1
netsh advfirewall firewall add rule name="Seleccion de personal VPN" dir=in action=allow protocol=TCP localport=8443 localip=%IPVPN% remoteip=100.64.0.0/10 || goto error
echo.
echo Listo. Cierra la ventana del servidor si esta abierta y vuelve a abrirla.
echo Direccion para el Gerente: https://%IPVPN%:8443
echo Enviale el archivo datos\certificado\instalar-para-la-vpn.crt
pause
exit /b 0
:error
echo.
echo No se completo. Copia el mensaje de arriba para revisarlo.
pause
exit /b 1
