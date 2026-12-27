@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  echo Falta Python. Instalalo desde python.org y vuelve a ejecutar este archivo.
  pause & exit /b 1
)
if not exist entorno py -3 -m venv entorno || goto error
entorno\Scripts\python -m pip install -r requirements.txt || goto error
entorno\Scripts\python app.py preparar || goto error
echo.
echo Por ahora solo se puede entrar desde este equipo.
echo Para abrirla a la red local con conexion cifrada, ejecuta activar-red.bat
echo Instalacion terminada. Ahora ejecuta iniciar.bat
pause
exit /b 0
:error
echo.
echo La instalacion no termino. Copia el mensaje de arriba para revisarlo.
pause
exit /b 1
