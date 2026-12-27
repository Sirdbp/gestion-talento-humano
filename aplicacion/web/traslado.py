"""Lleva los datos de un servidor a otro en un archivo cifrado.

Van la base, los archivos, la clave de los PDF y la conexión de correo. No van certificados ni el secreto de las
sesiones: el servidor nuevo crea los suyos. El archivo solo se abre con la clave que se muestra al crearlo."""
import datetime as dt
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from .base import conectar, preparar, respaldo

MARCA = b"TALENTO-TRASLADO-1\n"
TROZO = 1 << 20
SUELTOS = ("clave-pdf", "correo.json")
LETRAS = "abcdefghjkmnpqrstuvwxyz23456789"
TABLAS = (("Personas", "personal"), ("Candidatos", "candidatos"), ("Vacantes", "vacantes"), ("Datos de expediente", "expediente"),
          ("Compromisos", "plazos"), ("Archivos adjuntos", "archivos"), ("Informes", "informes"), ("Cuentas", "usuarios"))


def _cifrador(clave, sal):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return AESGCM(Scrypt(salt=sal, length=32, n=2 ** 15, r=8, p=1).derive("".join(clave.lower().split()).replace("-", "").encode()))


def cifrar(origen, destino, clave):
    """Por trozos numerados, y el último marcado: si falta, sobra o cambia algo, no se abre."""
    sal, inicio, n = secrets.token_bytes(16), secrets.token_bytes(8), 0
    c = _cifrador(clave, sal)
    with open(origen, "rb") as a, open(destino, "wb") as b:
        b.write(MARCA + sal + inicio)
        trozo = a.read(TROZO)
        while True:
            sigue = a.read(TROZO)
            b.write(c.encrypt(inicio + n.to_bytes(4, "big"), trozo, b"sigue" if sigue else b"fin"))
            if not sigue:
                return
            trozo, n = sigue, n + 1


def descifrar(origen, destino, clave):
    from cryptography.exceptions import InvalidTag
    with open(origen, "rb") as a, open(destino, "wb") as b:
        if a.read(len(MARCA)) != MARCA:
            raise ValueError("Ese archivo no es un traslado de esta aplicación.")
        sal, inicio, n = a.read(16), a.read(8), 0
        c, trozo = _cifrador(clave, sal), a.read(TROZO + 16)
        try:
            while True:
                sigue = a.read(TROZO + 16)
                b.write(c.decrypt(inicio + n.to_bytes(4, "big"), trozo, b"sigue" if sigue else b"fin"))
                if not sigue:
                    return
                trozo, n = sigue, n + 1
        except InvalidTag:
            raise ValueError("La clave no es correcta o el archivo está dañado.") from None


def conteos(datos):
    con = conectar(datos)
    try:
        return [(t, con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]) for t, tabla in TABLAS]
    finally:
        con.close()


def aviso(datos):
    """Texto si los datos de este servidor ya se llevaron a otro."""
    f = Path(datos) / "trasladado.txt"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def empacar(datos, carpeta):
    """Crea el archivo cifrado y deja este servidor cerrado. Devuelve el archivo y su clave."""
    datos, carpeta = Path(datos), Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    clave = "-".join("".join(secrets.choice(LETRAS) for _ in range(4)) for _ in range(5))
    cuando = dt.datetime.now()
    destino = carpeta / f"traslado-{cuando:%Y%m%d-%H%M%S}.talento"
    with tempfile.TemporaryDirectory(dir=datos) as tmp:
        copia = respaldo(datos, tmp)
        with zipfile.ZipFile(copia, "a", zipfile.ZIP_DEFLATED) as z:
            for n in SUELTOS:
                if (datos / n).exists():
                    z.write(datos / n, n)
        cifrar(copia, destino, clave)
    (datos / "trasladado.txt").write_text(
        f"Los datos de este equipo se prepararon para otro servidor el {cuando:%d/%m/%Y a las %H:%M}.\n"
        "Para que no haya dos servidores con datos distintos, aquí la aplicación ya no se abre.\n"
        f"Si el traslado se canceló, borra este archivo y ábrela de nuevo: {datos / 'trasladado.txt'}\n", encoding="utf-8")
    return destino, clave


def recibir(datos, archivo, clave):
    """Pone los datos trasladados en un servidor recién instalado. Lo que había se guarda aparte. Lanza ValueError."""
    datos, archivo = Path(datos), Path(archivo)
    if not archivo.is_file():
        raise ValueError("No se encontró ese archivo.")
    preparar(datos)
    if any(n for t, n in conteos(datos) if t not in ("Cuentas", "Informes")):
        raise ValueError("Este servidor ya tiene datos de trabajo. El traslado solo se recibe en una instalación nueva.")
    with tempfile.TemporaryDirectory(dir=datos) as tmp:
        tmp = Path(tmp)
        descifrar(archivo, tmp / "t.zip", clave)
        with zipfile.ZipFile(tmp / "t.zip") as z:
            nombres = z.namelist()
            if "talento.db" not in nombres or any(n not in ("talento.db", *SUELTOS) and not re.fullmatch(r"archivos/[\w.-]+", n) for n in nombres):
                raise ValueError("El contenido del traslado no es el esperado.")
            z.extractall(tmp / "nuevo")
        nuevo = tmp / "nuevo"
        (nuevo / "archivos").mkdir(exist_ok=True)
        con = sqlite3.connect(nuevo / "talento.db")
        try:
            sano = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and not con.execute("PRAGMA foreign_key_check").fetchone()
            faltan = [r[0] for r in con.execute("SELECT archivo FROM archivos") if not (nuevo / "archivos" / r[0]).is_file()]
        finally:
            con.close()
        if not sano or faltan:
            raise ValueError("La base del traslado está dañada o le faltan archivos. No se cambió nada.")
        guardado = datos.parent / "respaldos" / f"antes-del-traslado-{dt.datetime.now():%Y%m%d-%H%M%S}"
        guardado.mkdir(parents=True)
        for n in ("talento.db", "talento.db-wal", "talento.db-shm", "archivos", *SUELTOS):
            if (datos / n).exists():
                shutil.move(datos / n, guardado / n)
        for n in ("archivos", *SUELTOS, "talento.db"):       # la base al final: es la que da por hecho el traslado
            if (nuevo / n).exists():
                os.replace(nuevo / n, datos / n)
    preparar(datos)
    return conteos(datos)
