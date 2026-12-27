"""Instalación en celulares, tabletas y computadores: icono propio, guía por dispositivo y certificado."""
import hashlib
import ssl

from flask import Flask, abort, current_app, jsonify, redirect, render_template, request, send_file, url_for

from .base import Rutas, carpeta, requiere
from .servidor import direcciones, rutas_certificado

rutas = Rutas()
# Lo que se puede abrir sin iniciar sesión. No contiene datos de personas.
PUBLICAS = {"manifiesto", "trabajador", "instalar", "certificado"}


def entidad_actual():
    """El certificado que corresponde a la entrada usada: la red local o la VPN."""
    return rutas_certificado(carpeta(), bool(request.environ.get("talento.vpn")))[2]


def huella():
    """Huella SHA-256 del certificado que se instala en los dispositivos, para compararla a la vista."""
    entidad = entidad_actual()
    if not entidad.exists():
        return ""
    h = hashlib.sha256(ssl.PEM_cert_to_DER_cert(entidad.read_text())).hexdigest().upper()
    return " ".join(h[i:i + 4] for i in range(0, len(h), 4))


@rutas.get("/manifiesto.webmanifest")
def manifiesto():
    def icono(archivo, lado, uso):
        return {"src": url_for("static", filename=f"iconos/{archivo}"), "sizes": f"{lado}x{lado}", "type": "image/png", "purpose": uso}
    r = jsonify(id="/", name="Talento Humano", short_name="Talento Humano", lang="es", start_url="/", scope="/",
                description="Selección de personal y control documental", display="standalone",
                background_color="#ffffff", theme_color="#f4f5f6",
                icons=[icono("icono-192.png", 192, "any"), icono("icono-512.png", 512, "any"),
                       icono("icono-recortable-512.png", 512, "maskable")])
    r.mimetype = "application/manifest+json"
    return r


@rutas.get("/sw.js")
def trabajador():
    return send_file(f"{current_app.static_folder}/sw.js", mimetype="text/javascript")


@rutas.get("/instalar")
def instalar():
    return render_template("instalar.html", huella=huella(), portal=False, destino=url_for("entrar"))


@rutas.get("/certificado.crt")
def certificado():
    entidad = entidad_actual()
    if not entidad.exists():
        abort(404)
    return send_file(entidad, mimetype="application/x-x509-ca-cert", as_attachment=True, download_name="talento-humano.crt")


@rutas.get("/administracion/dispositivos")
@requiere("administrar")
def dispositivos():
    lista, puerto = [], current_app.config["PUERTO"] + 1
    if current_app.config["EN_RED"]:
        import segno
        nombre, ips = direcciones()
        lista = [(d, f"http://{d}:{puerto}") for d in (*ips, nombre)]
        lista = [(u, segno.make(u, error="m").svg_inline(scale=5, border=2, omitsize=True, dark="#0a2550", light="#ffffff")) for _, u in lista]
    return render_template("dispositivos.html", lista=lista, huella=huella())


def crear_portal(app):
    """Página sin cifrar que solo entrega la guía y el certificado. No tiene acceso a la base de datos."""
    portal = Flask("portal", root_path=app.root_path)
    portal.config.update(CARPETA=app.config["CARPETA"])
    portal.jinja_env.filters.update(app.jinja_env.filters)
    portal.jinja_env.globals.update(modulo=lambda: "seleccion", puede=lambda _: False, csrf=lambda: "")
    portal.add_url_rule("/certificado.crt", "certificado", certificado)
    portal.add_url_rule("/manifiesto.webmanifest", "manifiesto", lambda: abort(404))

    @portal.get("/")
    def instalar():
        servidor = request.host.rsplit(":", 1)[0]
        permitidos = {d.lower() for d in (direcciones()[0], direcciones()[0] + ".local", "localhost", "127.0.0.1", *direcciones()[1])}
        if servidor.lower() not in permitidos:
            servidor = direcciones()[0]
        return render_template("instalar.html", huella=huella(), portal=True, destino=f"https://{servidor}:{app.config['PUERTO']}/instalar")

    portal.register_error_handler(404, lambda e: redirect("/"))
    portal.before_request(app.extensions["solo_red_local"])
    portal.after_request(app.extensions["cabeceras"])
    return portal
