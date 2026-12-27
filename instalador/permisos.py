"""Deja la carpeta solo para administradores y para quien usa este equipo ahora: guarda datos personales."""
import ctypes
import subprocess
import sys
from ctypes import wintypes

wts = ctypes.WinDLL("wtsapi32")


def de_la_sesion(clase):
    # Quien inició la sesión de Windows, aunque el permiso lo haya dado otra cuenta de administrador.
    texto, largo = wintypes.LPWSTR(), wintypes.DWORD()
    if not wts.WTSQuerySessionInformationW(None, wintypes.DWORD(0xFFFFFFFF), clase, ctypes.byref(texto), ctypes.byref(largo)):
        return ""
    try:
        return texto.value or ""
    finally:
        wts.WTSFreeMemory(texto)


usuario, dominio = de_la_sesion(5), de_la_sesion(7)
permisos = ["*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"]
if usuario:
    permisos.append((f"{dominio}\\{usuario}" if dominio else usuario) + ":(OI)(CI)M")
else:
    permisos.append("*S-1-5-4:(OI)(CI)M")       # quien esté usando el equipo
sys.exit(subprocess.run(["icacls", sys.argv[1], "/inheritance:r", "/grant:r", *permisos], creationflags=0x08000000).returncode)
