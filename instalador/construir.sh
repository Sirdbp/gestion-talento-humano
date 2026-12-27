#!/bin/bash
# Uso: construir.sh CODIGO PYTHON(carpeta tools del paquete NuGet) RUEDAS MANUALES VERSION SALIDA
set -e
cd "$(dirname "$0")"; C=$1 P=$2 R=$3 M=$4 V=$5 S=$6
rm -rf carga; mkdir -p carga/manuales
cp -r "$C"/{web,templates,static,app.py,calculos.py,lectura.py,esquema.sql,LEEME.md,iniciar.bat,abrir.bat,respaldo.bat,clave-nueva.bat,primera-vez.bat,llevar-datos.bat,recibir-datos.bat,activar-red.bat,activar-vpn.bat} carga/
cp -r "$P" carga/python
cp "$M"/*.pdf carga/manuales/ 2>/dev/null || true
cp icono.ico carga/
cd carga/python
rm -rf include libs Lib/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,pydoc_data,venv} Lib/turtle.py DLLs/{_tkinter.pyd,tcl*,tk*,_test*,_ctypes_test.pyd} python.nuspec
mkdir -p Lib/site-packages; rm -rf Lib/site-packages/*
for w in "$R"/*.whl; do unzip -qo "$w" -d Lib/site-packages; done
cd ../..
find carga -name __pycache__ -prune -exec rm -rf {} +; find carga/python -name tests -type d -prune -exec rm -rf {} +
: > borrar.nsh; for f in $(cd carga; ls -p | grep -v /); do echo "Delete \"\$INSTDIR\\$f\"" >> borrar.nsh; done
printf '\xef\xbb\xbf' > armado.nsi; cat instalador.nsi >> armado.nsi
makensis -V2 -INPUTCHARSET UTF8 -DVERSION="$V" -DSALIDA="$S" armado.nsi
