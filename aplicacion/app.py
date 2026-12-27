"""Selección de personal: servidor web para la red local.

    python app.py preparar          crea la base y las cuentas que falten
    python app.py servir            atiende en el puerto 8080 (variable PUERTO)
    python app.py abrir             muestra la aplicación en el navegador de este equipo
    python app.py certificado       crea el certificado para atender a la red con cifrado
    python app.py vpn               prepara la entrada por VPN; lee «netbird status --json»
    python app.py clave USUARIO     genera una clave temporal
    python app.py respaldo CARPETA  copia base de datos y archivos en un zip
    python app.py empacar           prepara los datos, cifrados, para llevarlos a otro servidor
    python app.py recibir           pone aquí los datos de otro servidor
"""
import os
import sys
import threading
import time
import webbrowser

from werkzeug.security import generate_password_hash

from web import carpeta_de_datos, crear_app
from web import traslado
from web.administracion import correr_pendientes
from web.base import clave_temporal, conectar, preparar, respaldo
from web.servidor import activar_vpn, crear_certificado, direccion_local, ocupado, rutas_certificado, servir


def iniciar_rutinas(app):
    def reloj():
        while True:
            try:
                correr_pendientes(app)
            except Exception:
                app.logger.exception("Falló la revisión de rutinas")
            time.sleep(60)
    threading.Thread(target=reloj, daemon=True).start()


def mostrar(nuevas):
    if nuevas:
        print("\nCLAVES TEMPORALES. Anótalas ahora: no se vuelven a mostrar.\n")
        for rol, usuario, clave in nuevas:
            print(f"  {rol:<32} usuario: {usuario:<14} clave: {clave}")
        print("\nCada persona deberá cambiar la suya al entrar por primera vez.\n", flush=True)


def mostrar_conteos(conteos):
    for t, n in conteos:
        print(f"  {t:<22}{n:>8}")


def principal(args):
    datos, puerto = carpeta_de_datos(), int(os.environ.get("PUERTO", "8080"))
    orden = args[0] if args else ""
    if orden in ("empacar", "recibir") and ocupado(puerto):
        sys.exit("Primero cierra la ventana «Servidor de Talento Humano» y repite.")
    if orden == "preparar":
        nuevas = preparar(datos)
        mostrar(nuevas)
        if not nuevas:
            print("Las cuentas ya existían; no se cambió ninguna clave.")
    elif orden == "servir":
        if ocupado(puerto):
            sys.exit(f"La aplicación ya está abierta en otra ventana, así que no hace falta abrirla de nuevo.\n"
                     f"Si no la encuentras, otro programa está usando el puerto {puerto}.")
        if traslado.aviso(datos):
            sys.exit(traslado.aviso(datos))
        mostrar(preparar(datos))
        servir(crear_app, datos, puerto, iniciar_rutinas)
    elif orden == "abrir":
        if not ocupado(puerto):
            sys.exit("La aplicación está cerrada. Abre primero «Servidor de Talento Humano».")
        webbrowser.open(direccion_local(datos, puerto))
    elif orden == "certificado":
        entidad, nombre, ips = crear_certificado(datos)
        print(f"Certificado creado para {', '.join([nombre, *ips])}.\nInstala este archivo en los demás equipos: {entidad}")
    elif orden == "vpn":
        if not rutas_certificado(datos)[0].exists():
            sys.exit("Primero ejecuta activar-red.bat.")
        try:
            ip, entidad = activar_vpn(datos, sys.stdin.read())
        except ValueError as e:
            sys.exit(str(e))
        print(f"{ip}\n{entidad}")
    elif orden == "clave" and len(args) == 2:
        con, clave = conectar(datos), clave_temporal()
        r = con.execute("UPDATE usuarios SET clave=?, cambiar_clave=1, sesion=sesion+1, fallos=0,"
                        " bloqueado_hasta=0, activo=1 WHERE usuario=?",
                        (generate_password_hash(clave), args[1]))
        con.commit()
        con.close()
        if not r.rowcount:
            sys.exit(f"No existe el usuario {args[1]}.")
        print(f"Clave temporal de {args[1]}: {clave}")
    elif orden == "respaldo" and len(args) == 2:
        print("Respaldo creado:", respaldo(datos, args[1]))
    elif orden == "empacar":
        archivo, clave = traslado.empacar(datos, datos.parent / "traslado")
        print(f"Traslado preparado: {archivo}\n\nClave para abrirlo: {clave}\n\n"
              "Anótala en papel: no se vuelve a mostrar. Lleva el archivo en una memoria USB, nunca con su clave.\n\nLo que debe llegar:")
        mostrar_conteos(traslado.conteos(datos))
    elif orden == "recibir":
        archivo = input("Arrastra aquí el archivo .talento y presiona Enter: ").strip().strip('"')
        try:
            r = traslado.recibir(datos, archivo, input("Clave del traslado: "))
        except ValueError as e:
            sys.exit(str(e))
        print("\nDatos recibidos. Compara estas cantidades con las del equipo anterior:")
        mostrar_conteos(r)
        print("\nLas personas entran con el usuario y la clave que ya tenían.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    principal(sys.argv[1:])
