"""Módulo de administración: cuentas, rutinas, copias y auditoría."""
import datetime as dt
import re
import sqlite3

from flask import abort, current_app, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .base import (FRECUENCIAS, ROLES, Rutas, SOLO_ADMINISTRAN, TAREAS, ahora, anotar, arg, bd, carpeta, clave_temporal,
    filas, puede, requiere, respaldo, una)
from . import correo, pdf, plazos
from .acceso import verificar
from .informes import crear_informe, datos_operativo
from .plantillas import gerencial

rutas = Rutas()


def siguiente(frecuencia, desde):
    """Próxima ejecución, a las 6:00: cada día, cada lunes o cada día 1."""
    d = desde.replace(hour=6, minute=0, second=0, microsecond=0)
    while d <= desde or (frecuencia == "Semanal" and d.weekday()) or (frecuencia == "Mensual" and d.day != 1):
        d += dt.timedelta(1)
    return d.strftime("%Y-%m-%d %H:%M:%S")


def ejecutar(tarea):
    if tarea == "respaldo":
        return f"Copia guardada: {respaldo(carpeta(), carpeta().parent / 'respaldos').name}"
    if tarea == "compromisos":
        return plazos.revisar()
    if tarea == "gerencial":
        previo = dt.date.today().replace(day=1) - dt.timedelta(1)
        d = gerencial("ejecutivo", previo.year, previo.month, previo.month)
    else:
        d = datos_operativo()
    return una("SELECT titulo FROM informes WHERE id = ?", crear_informe(tarea, d, "Rutina automática"))["titulo"]


def correr_rutina(r, quien):
    try:
        res = ejecutar(r["tarea"])
    except Exception as e:
        bd().rollback()
        current_app.logger.exception("Falló la rutina %s", r["id"])
        res = f"Falló: {e}"
    proxima = siguiente(r["frecuencia"], dt.datetime.now())
    if r["tarea"] == "compromisos" and res.startswith("Falló"):   # los avisos no esperan al día siguiente
        proxima = (dt.datetime.now() + dt.timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
    bd().execute("UPDATE rutinas SET ultima = ?, resultado = ?, proxima = ? WHERE id = ?",
                 (ahora(), res, proxima, r["id"]))
    anotar("Rutina ejecutada", f"{TAREAS[r['tarea']]}: {res}", usuario=quien)
    bd().commit()
    return res


def correr_pendientes(app):
    """Lo llama el servidor cada minuto. Si estuvo apagado, se pone al día una sola vez."""
    with app.app_context():
        # Los plazos corren cada día aunque alguien pause la rutina de avisos.
        if app.extensions.get("plazos_al_dia") != dt.date.today():
            plazos.sincronizar()
            bd().commit()
            app.extensions["plazos_al_dia"] = dt.date.today()
        for r in filas("SELECT * FROM rutinas WHERE activa = 1 AND proxima <= ?", ahora()):
            correr_rutina(r, "Rutina automática")


@rutas.route("/administracion/rutinas", methods=["GET", "POST"])
@requiere("rutinas")
def rutinas():
    if request.method == "POST":
        accion = request.form.get("accion")
        if accion == "crear":
            tarea, frec = request.form.get("tarea"), request.form.get("frecuencia")
            if tarea not in TAREAS or frec not in FRECUENCIAS:
                abort(404)
            bd().execute("INSERT INTO rutinas (tarea, frecuencia, proxima) VALUES (?,?,?)",
                         (tarea, frec, siguiente(frec, dt.datetime.now())))
            anotar("Rutina creada", f"{TAREAS[tarea]}, {frec.lower()}")
            flash("Rutina creada.", "ok")
        else:
            r = una("SELECT * FROM rutinas WHERE id = ?", request.form.get("id", type=int))
            if accion == "ejecutar":
                flash(correr_rutina(r, g.usuario["nombre"]), "ok")
            elif accion == "alternar":
                bd().execute("UPDATE rutinas SET activa = 1 - activa, proxima = ? WHERE id = ?",
                             (siguiente(r["frecuencia"], dt.datetime.now()), r["id"]))
                anotar("Rutina pausada" if r["activa"] else "Rutina reanudada", TAREAS[r["tarea"]])
        bd().commit()
        return redirect(url_for("rutinas"))
    return render_template("rutinas.html", rutinas=filas("SELECT * FROM rutinas ORDER BY id"),
                           TAREAS=TAREAS, FRECUENCIAS=FRECUENCIAS)


def asignables():
    """Los perfiles que puede dar y manejar quien está dentro."""
    return {k: t for k, t in ROLES.items() if puede("cuentas_admin") or k not in SOLO_ADMINISTRAN}


def datos_de_cuenta(u=None):
    """Lee y revisa el formulario de una cuenta. Lanza ValueError."""
    f = request.form
    usuario, nombre, mail = f.get("usuario", "").strip(), f.get("nombre", "").strip()[:120], f.get("correo", "").strip().lower()
    propia = u and u["id"] == g.usuario["id"]
    rol = u["rol"] if propia else f.get("rol", u["rol"] if u else "")
    if not nombre or not correo.valido(mail):
        raise ValueError("Usuario, nombre y un correo válido son obligatorios.")
    if usuario != (u["usuario"] if u else "") and not re.fullmatch(r"[\w.@-]{3,60}", usuario):
        raise ValueError("El usuario debe tener entre 3 y 60 letras o números, sin espacios.")
    if not propia and rol not in asignables():
        raise ValueError("Elige el perfil de la cuenta.")
    # La auditoría guarda el nombre: dos cuentas vigentes con el mismo no se podrían distinguir.
    if any(x["nombre"].casefold() == nombre.casefold() and x["id"] != (u["id"] if u else 0)
           for x in filas("SELECT id, nombre FROM usuarios WHERE eliminado = ''")):
        raise ValueError("Ya hay una cuenta con ese nombre.")
    if u and u["rol"] == "analista" != rol and a_cargo(u["id"]):
        raise ValueError(f"{u['nombre']} es responsable de {a_cargo(u['id'])} personas. Pásalas a otra analista antes de cambiar el perfil.")
    return usuario, nombre, mail, rol


def a_cargo(uid):
    return una("SELECT COUNT(*) AS n FROM personal WHERE analista_id = ?", uid)["n"]


def eliminar_cuenta(u):
    """La fila se conserva sin acceso, porque los archivos e importaciones muestran quién los subió. Lanza ValueError."""
    if not verificar(g.usuario["usuario"], request.form.get("mi_clave", "")):
        raise ValueError("Tu clave no es correcta. La cuenta no se eliminó.")
    n, detalle = a_cargo(u["id"]), f"{ROLES[u['rol']]}: {u['nombre']} ({u['usuario']})"
    if n:
        pasa = request.form.get("pasa", "")
        otra = next((a for a in plazos.analistas() if str(a["id"]) == pasa and a["id"] != u["id"]), None)
        if not otra and pasa != "nadie":
            raise ValueError(f"{u['nombre']} es responsable de {n} personas. Elige quién sigue con ellas.")
        bd().execute("UPDATE personal SET analista_id = ? WHERE analista_id = ?", (otra["id"] if otra else None, u["id"]))
        detalle += f". Sus {n} personas " + (f"pasan a {otra['nombre']}" if otra else "quedan sin responsable")
    # Se libera el nombre de usuario para poder usarlo en otra cuenta.
    bd().execute("UPDATE usuarios SET eliminado = ?, activo = 0, usuario = ?, clave = '', correo = '', sesion = sesion + 1 WHERE id = ?",
                 (ahora(), f"(eliminada {u['id']})", u["id"]))
    anotar("Cuenta eliminada", detalle)


@rutas.route("/administracion/usuarios", methods=["GET", "POST"])
@requiere("usuarios")
def usuarios():
    temporal, accion, nueva = None, request.form.get("accion"), {}
    if request.method == "POST":
        try:
            if accion == "crear":
                nueva = request.form
                usuario, nombre, mail, rol = datos_de_cuenta()
                temporal = (usuario, clave_temporal())
                bd().execute("INSERT INTO usuarios (usuario, nombre, correo, rol, clave) VALUES (?,?,?,?,?)",
                             (usuario, nombre, mail, rol, generate_password_hash(temporal[1])))
                anotar("Cuenta creada", f"{ROLES[rol]}: {nombre} ({usuario}, {mail})")
                nueva = {}
            else:
                u = una("SELECT * FROM usuarios WHERE id = ? AND eliminado = ''", request.form.get("id", type=int))
                propia = u["id"] == g.usuario["id"]
                if not propia and u["rol"] not in asignables():
                    abort(403)
                if accion == "guardar":
                    usuario, nombre, mail, rol = datos_de_cuenta(u)
                    activo = 1 if propia or request.form.get("activo") else 0
                    bd().execute("UPDATE usuarios SET usuario=?, nombre=?, correo=?, rol=?, activo=? WHERE id=?",
                                 (usuario, nombre, mail, rol, activo, u["id"]))
                    anotar("Cuenta modificada", (f"{ROLES[u['rol']]} → " if rol != u["rol"] else "")
                           + f"{ROLES[rol]}: {nombre} ({usuario}, {mail}), " + ("activa" if activo else "desactivada"))
                    flash("Cuenta actualizada.", "ok")
                elif accion == "clave" and not propia:
                    temporal = (u["usuario"], clave_temporal())
                    bd().execute("UPDATE usuarios SET clave=?, cambiar_clave=1, sesion=sesion+1, fallos=0,"
                                 " bloqueado_hasta=0 WHERE id=?", (generate_password_hash(temporal[1]), u["id"]))
                    anotar("Clave temporal generada", u["nombre"])
                elif accion == "eliminar":
                    if propia:      # así siempre queda al menos un Superadministrador
                        raise ValueError("No puedes eliminar tu propia cuenta.")
                    eliminar_cuenta(u)
                    flash(f"Se eliminó la cuenta de {u['nombre']}. Lo que hizo sigue en la auditoría.", "ok")
            bd().commit()
        except (ValueError, sqlite3.IntegrityError) as e:
            temporal = None
            bd().rollback()
            flash("Ese usuario ya existe." if isinstance(e, sqlite3.IntegrityError) else str(e), "error")
    return render_template("usuarios.html", temporal=temporal, nueva=nueva, asignables=asignables(),
                           usuarios=filas("SELECT u.*, (SELECT COUNT(*) FROM personal p WHERE p.analista_id = u.id) AS a_cargo"
                                          " FROM usuarios u WHERE eliminado = '' ORDER BY id"))


@rutas.get("/administracion/auditoria")
@requiere("auditar")
def auditoria():
    pag = max(1, request.args.get("p", 1, type=int))
    filtros = {k: arg(k) for k in ("usuario", "accion") if arg(k)}
    donde = " AND ".join(f"{k} = ?" for k in filtros) or "1"
    r = filas(f"SELECT * FROM auditoria WHERE {donde} ORDER BY id DESC LIMIT 101 OFFSET ?",
              *filtros.values(), (pag - 1) * 100)
    distintos = {k: [f[0] for f in filas(f"SELECT DISTINCT {k} FROM auditoria ORDER BY 1")] for k in ("usuario", "accion")}
    return render_template("auditoria.html", filas=r[:100], pag=pag, hay_mas=len(r) > 100, filtros=filtros, **distintos)


@rutas.get("/administracion")
@requiere("administrar")
def administracion():
    copias = sorted((carpeta().parent / "respaldos").glob("seleccion-*.zip"), key=lambda p: p.stat().st_mtime)
    ultima = dt.datetime.fromtimestamp(copias[-1].stat().st_mtime) if copias else None
    return render_template(
        "administracion.html", usuarios=filas("SELECT * FROM usuarios WHERE eliminado = '' ORDER BY id"),
        rutinas=filas("SELECT * FROM rutinas WHERE activa = 1 ORDER BY proxima"), TAREAS=TAREAS,
        clave_pdf=pdf.archivo_clave().exists(), copia=ultima.strftime("%Y-%m-%d %H:%M") if ultima else "",
        dias_copia=(dt.datetime.now() - ultima).days if ultima else None,
        hoy=una("SELECT COUNT(*) AS n FROM auditoria WHERE fecha >= ?", dt.date.today().isoformat())["n"],
        actividad=filas("SELECT * FROM auditoria ORDER BY id DESC LIMIT 10") if puede("auditar") else [])


@rutas.post("/administracion/respaldo")
@requiere("seguridad")
def respaldar():
    try:
        res = ejecutar("respaldo")
        anotar("Copia de respaldo", res)
        bd().commit()
        flash(f"{res}. Está en la carpeta respaldos del servidor.", "ok")
    except OSError as e:
        current_app.logger.exception("Falló el respaldo")
        flash(f"No se pudo guardar la copia: {e}", "error")
    return redirect(url_for("administracion"))


@rutas.post("/administracion/clave-pdf")
@requiere("seguridad")
def clave_pdf():
    nueva = request.form.get("nueva", "")
    if not check_password_hash(g.usuario["clave"], request.form.get("actual", "")):
        flash("Tu clave de ingreso no es correcta.", "error")
    elif not 8 <= len(nueva) <= 64 or not nueva.isascii():
        flash("La clave de los PDF debe tener entre 8 y 64 caracteres, sin tildes ni eñes.", "error")
    elif nueva != request.form.get("repetir"):
        flash("Las dos claves de los PDF no coinciden.", "error")
    else:
        pdf.guardar_clave(nueva)
        anotar("Clave de los PDF cambiada")
        bd().commit()
        flash("Clave guardada. Protege los PDF que se descarguen desde ahora.", "ok")
    return redirect(url_for("administracion"))
