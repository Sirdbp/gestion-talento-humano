"""Arma la aplicación web con sus partes."""
import os
from pathlib import Path

from flask import Flask

import calculos
import lectura
from . import acceso, administracion, archivos, consultas, fichas, formato, importacion, informes, instalador, plazos
from .base import INACTIVIDAD, ROLES, TIPOS_ARCHIVO, cerrar, preparar, puede

RAIZ = Path(__file__).resolve().parents[1]


def carpeta_de_datos():
    return Path(os.environ.get("DATOS") or RAIZ / "datos")


def crear_app(datos=None, https=False, puerto=8080):
    datos = Path(datos or carpeta_de_datos())
    preparar(datos)
    app = Flask(__name__, root_path=str(RAIZ))
    app.config.update(
        CARPETA=datos, PUERTO=puerto, EN_RED=https,
        SECRET_KEY=(datos / "secreto").read_text().strip(),
        MAX_CONTENT_LENGTH=25 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SECURE=https,
        PERMANENT_SESSION_LIFETIME=INACTIVIDAD, SESSION_COOKIE_NAME="seleccion")
    app.extensions.update(fallos_ip={}, solo_red_local=acceso.solo_red_local, cabeceras=acceso.cabeceras)
    app.jinja_env.globals.update(modulo=acceso.modulo, puede=puede, solo_administra=acceso.solo_administra, csrf=acceso.ficha, ROLES=ROLES, L=lectura, C=calculos,
                                 TIPOS_ARCHIVO=TIPOS_ARCHIVO, TAREAS_CAND=consultas.TAREAS_CAND)
    app.jinja_env.filters.update(num=formato.num, dia=formato.dia, titulo=formato.titulo)
    app.teardown_appcontext(cerrar)
    app.before_request(acceso.controlar)
    app.after_request(acceso.cabeceras)
    acceso.registrar_errores(app)
    for parte in (acceso, consultas, informes, fichas, archivos, importacion, administracion, instalador, plazos):
        parte.rutas.registrar(app)
    return app
