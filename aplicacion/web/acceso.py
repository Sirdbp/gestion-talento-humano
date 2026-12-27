"""Inicio de sesión, controles de cada petición y clave propia."""
import hmac
import ipaddress
import secrets
import time

from flask import abort, current_app, flash, g, make_response, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import correo
from .base import SOLO_ADMINISTRAN, Rutas, anotar, bd
from .instalador import PUBLICAS
from .servidor import RED_VPN

DURACION_MAXIMA = 10 * 3600     # segundos: después hay que entrar de nuevo, aunque haya actividad
BLOQUEO = 600                   # segundos de espera tras varios intentos fallidos
INTENTOS_CUENTA, INTENTOS_EQUIPO = 5, 20
ERROR_ENTRADA = ("Usuario o clave incorrectos. Después de varios intentos fallidos hay que esperar 10 minutos "
                 "o pedir una clave nueva.")
CLAVE_FALSA = generate_password_hash(secrets.token_hex(8))

rutas = Rutas()


def ficha():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def solo_administra():
    return bool(g.get("usuario")) and g.usuario["rol"] in SOLO_ADMINISTRAN


def modulo():
    return "admin" if request.path.startswith("/administracion") or solo_administra() else "seleccion"


def solo_red_local():
    try:
        ip = ipaddress.ip_address(request.remote_addr or "")
        ip = getattr(ip, "ipv4_mapped", None) or ip
    except ValueError:
        abort(403)
    if ip not in RED_VPN if request.environ.get("talento.vpn") else not (ip.is_private or ip.is_loopback):
        abort(403)


def controlar():
    solo_red_local()
    g.usuario = None
    if request.endpoint == "static" or request.endpoint in PUBLICAS:
        return
    if "uid" in session:
        u = bd().execute("SELECT * FROM usuarios WHERE id = ? AND activo = 1 AND sesion = ?",
                         (session["uid"], session.get("sesion"))).fetchone()
        if u is None or time.time() - session.get("desde", 0) > DURACION_MAXIMA:
            session.clear()
            u = None
        g.usuario = u
    if request.method == "POST" and not ("csrf" in session and hmac.compare_digest(
            request.form.get("csrf", "").encode(), session["csrf"].encode())):
        flash("La página había caducado. Vuelve a intentarlo.", "error")
        return redirect(url_for("inicio"))
    if request.endpoint == "entrar":
        return
    if g.usuario is None:
        return redirect(url_for("entrar"))
    if g.usuario["cambiar_clave"] and request.endpoint not in ("mi_clave", "salir"):
        return redirect(url_for("mi_clave"))
    if not g.usuario["correo"] and request.endpoint not in ("mi_clave", "mi_correo", "salir"):
        return redirect(url_for("mi_correo"))
    # Los perfiles de administración no ven candidatos, expedientes ni informes.
    if solo_administra() and not request.path.startswith("/administracion") and request.endpoint not in ("mi_clave", "mi_correo", "salir"):
        if request.endpoint != "inicio":
            abort(403)
        return redirect(url_for("administracion"))


def cabeceras(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none';"
        " form-action 'self'; frame-ancestors 'none'")
    r.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.endpoint != "static":
        r.headers["Cache-Control"] = "no-store"
    return r


def pagina_error(codigo, mensaje):
    return render_template("error.html", mensaje=mensaje), codigo


def registrar_errores(app):
    for codigo, mensaje in ((403, "Tu rol no tiene permiso para esta acción."), (404, "No se encontró lo que buscas."),
                            (413, "El archivo supera el límite de 25 MB."),
                            (500, "Algo falló y el cambio no se guardó. Vuelve a intentarlo.")):
        app.register_error_handler(codigo, lambda e, c=codigo, m=mensaje: pagina_error(c, m))


def fallos_del_equipo():
    """Horas de los intentos fallidos recientes desde este equipo, con cualquier usuario."""
    todos, limite = current_app.extensions["fallos_ip"], time.time() - BLOQUEO
    for ip in [ip for ip, horas in list(todos.items()) if horas[-1] < limite]:
        todos.pop(ip, None)
    return [t for t in todos.get(request.remote_addr, []) if t > limite]


def anotar_fallo(u):
    current_app.extensions["fallos_ip"][request.remote_addr] = [*fallos_del_equipo(), time.time()]
    if u and u["bloqueado_hasta"] <= time.time():
        f = u["fallos"] + 1
        bd().execute("UPDATE usuarios SET fallos = ?, bloqueado_hasta = ? WHERE id = ?",
                     (f % INTENTOS_CUENTA, time.time() + BLOQUEO if f >= INTENTOS_CUENTA else 0, u["id"]))
        anotar("Intento de ingreso fallido", f"Desde {request.remote_addr}", usuario=u["nombre"])
        bd().commit()


def verificar(usuario, clave):
    """La cuenta, si el usuario y la clave son correctos. Los fallos cuentan para el bloqueo."""
    if len(fallos_del_equipo()) >= INTENTOS_EQUIPO:
        return None
    u = bd().execute("SELECT * FROM usuarios WHERE usuario = ?", (usuario,)).fetchone()
    ok = check_password_hash(u["clave"] if u else CLAVE_FALSA, clave)
    if not (u and ok and u["activo"] and u["bloqueado_hasta"] <= time.time()):
        anotar_fallo(u)
        return None
    bd().execute("UPDATE usuarios SET fallos = 0 WHERE id = ?", (u["id"],))
    return u


@rutas.route("/entrar", methods=["GET", "POST"])
def entrar():
    if request.method == "POST":
        if len(fallos_del_equipo()) >= INTENTOS_EQUIPO:
            flash(ERROR_ENTRADA, "error")
            return render_template("entrar.html"), 429
        u = verificar(request.form.get("usuario", "").strip(), request.form.get("clave", ""))
        if u:
            session.clear()
            session.permanent = True
            session.update(uid=u["id"], sesion=u["sesion"], desde=time.time(), recien=True)
            anotar("Inicio de sesión", f"Desde {request.remote_addr}", usuario=u["nombre"])
            bd().commit()
            return redirect(url_for("inicio"))
        flash(ERROR_ENTRADA, "error")
    # La bienvenida sale solo la primera vez en cada equipo, y nunca tapa un aviso.
    elif "sigue" not in request.args and "bienvenida" not in request.cookies and "_flashes" not in session:
        return render_template("bienvenida.html")
    r = make_response(render_template("entrar.html"))
    r.set_cookie("bienvenida", "1", max_age=365 * 86400, httponly=True, samesite="Strict", secure=current_app.config["SESSION_COOKIE_SECURE"])
    return r


@rutas.post("/salir")
def salir():
    # Cambiar el número de sesión invalida también cualquier copia de la cookie.
    bd().execute("UPDATE usuarios SET sesion = sesion + 1 WHERE id = ?", (g.usuario["id"],))
    bd().commit()
    session.clear()
    return redirect(url_for("entrar"))


def problema_de_clave(nueva, usuario):
    if len(nueva) < 10:
        return "La clave nueva debe tener al menos 10 caracteres."
    if usuario.lower() in nueva.lower() or len(set(nueva)) < 5 or nueva.lower() in "abcdefghijklmnopqrstuvwxyz 01234567890123456789 qwertyuiopasdfghjkl":
        return "Esa clave es fácil de adivinar. No uses tu usuario, secuencias ni caracteres repetidos."
    return ""


@rutas.route("/mi-clave", methods=["GET", "POST"])
def mi_clave():
    if request.method == "POST":
        nueva = request.form.get("nueva", "")
        if not check_password_hash(g.usuario["clave"], request.form.get("actual", "")):
            flash("La clave actual no es correcta.", "error")
        elif problema_de_clave(nueva, g.usuario["usuario"]):
            flash(problema_de_clave(nueva, g.usuario["usuario"]), "error")
        elif nueva != request.form.get("repetir"):
            flash("Las dos claves nuevas no coinciden.", "error")
        elif nueva == request.form.get("actual"):
            flash("La clave nueva debe ser distinta de la actual.", "error")
        else:
            s = g.usuario["sesion"] + 1
            bd().execute("UPDATE usuarios SET clave = ?, cambiar_clave = 0, sesion = ? WHERE id = ?",
                         (generate_password_hash(nueva), s, g.usuario["id"]))
            anotar("Cambio de clave propia")
            bd().commit()
            session["sesion"] = s
            flash("Clave actualizada.", "ok")
            return redirect(url_for("inicio"))
    return render_template("mi_clave.html")


@rutas.route("/mi-correo", methods=["GET", "POST"])
def mi_correo():
    """Cada cuenta necesita un correo. Después solo se cambia en Administración."""
    if g.usuario["correo"]:
        return redirect(url_for("inicio"))
    if request.method == "POST":
        nuevo = request.form.get("correo", "").strip().lower()
        if correo.valido(nuevo):
            bd().execute("UPDATE usuarios SET correo = ? WHERE id = ?", (nuevo, g.usuario["id"]))
            anotar("Correo registrado", nuevo)
            bd().commit()
            flash("Correo guardado.", "ok")
            return redirect(url_for("inicio"))
        flash("Escribe un correo válido.", "error")
    return render_template("mi_correo.html")
