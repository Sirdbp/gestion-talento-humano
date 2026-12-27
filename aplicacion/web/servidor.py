"""Atiende a los navegadores: sin certificado, solo a este equipo; con certificado, a la red y cifrado."""
import datetime as dt
import ipaddress
import json
import re
import socket
import sys
import threading

VIGENCIA = dt.timedelta(days=800)
PUERTO_VPN = 8443
ESPERA_SALUDO = 5      # segundos para empezar a hablar
RED_VPN = ipaddress.ip_network("100.64.0.0/10")   # direcciones que reparte la VPN


def rutas_certificado(datos, vpn=False):
    d = datos / "certificado"
    if vpn:
        return d / "vpn.crt", d / "vpn.key", d / "instalar-para-la-vpn.crt"
    return d / "servidor.crt", d / "servidor.key", d / "instalar-en-los-equipos.crt"


def direcciones():
    """Nombre y direcciones privadas de este equipo."""
    nombre = socket.gethostname()
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(nombre, None, socket.AF_INET)}
    except OSError:
        ips = set()
    return nombre, sorted(i for i in ips if ipaddress.ip_address(i).is_private and not i.startswith(("127.", "169.254.")))


def ocupado(puerto):
    """¿Ya hay algo atendiendo en este puerto? En Windows, dos copias podrían llegar a abrirse a la vez."""
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", puerto)) == 0


def direccion_local(datos, puerto):
    crt, clave, _ = rutas_certificado(datos)
    return f"https://{socket.gethostname()}:{puerto}" if crt.exists() and clave.exists() else f"http://127.0.0.1:{puerto}"


def crear_certificado(datos, vpn=None):
    """Crea el certificado del servidor y la entidad que lo firma. La clave de esa entidad no se guarda:
    así nadie puede usarla para firmar otros sitios en los equipos que confíen en ella.
    Con vpn (dirección y nombre en la VPN) crea uno aparte: el de la red local no cambia."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    crt, clave, entidad = rutas_certificado(datos, bool(vpn))
    crt.parent.mkdir(exist_ok=True)
    nombre, ips = (vpn[1] or vpn[0], [vpn[0]]) if vpn else direcciones()
    desde = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)

    def llamado(t):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, t)])

    def armar(sujeto, emisor, publica, es_entidad):
        return (x509.CertificateBuilder().subject_name(sujeto).issuer_name(emisor).public_key(publica)
                .serial_number(x509.random_serial_number()).not_valid_before(desde).not_valid_after(desde + VIGENCIA)
                .add_extension(x509.BasicConstraints(ca=es_entidad, path_length=0 if es_entidad else None), critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(publica), critical=False)
                .add_extension(x509.KeyUsage(digital_signature=not es_entidad, key_cert_sign=es_entidad, crl_sign=es_entidad,
                                             content_commitment=False, key_encipherment=False, data_encipherment=False,
                                             key_agreement=False, encipher_only=False, decipher_only=False), critical=True))
    k_ent, k_srv = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    emisor = llamado(f"Talento Humano, {'VPN' if vpn else 'servidor'} {nombre}"[:64])
    c_ent = armar(emisor, emisor, k_ent.public_key(), True).sign(k_ent, hashes.SHA256())
    if vpn:
        nombres = [x509.DNSName(vpn[1])] if vpn[1] else []
    else:
        nombres = [x509.DNSName(n) for n in dict.fromkeys((nombre, nombre.lower(), nombre.lower() + ".local", "localhost"))]
        ips = ["127.0.0.1", *ips]
    nombres += [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
    c_srv = (armar(llamado(nombre[:64]), emisor, k_srv.public_key(), False)
             .add_extension(x509.SubjectAlternativeName(nombres), critical=False)
             .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(k_ent.public_key()), critical=False)
             .sign(k_ent, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    clave.touch(mode=0o600)
    clave.write_bytes(k_srv.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    crt.write_bytes(c_srv.public_bytes(pem))
    entidad.write_bytes(c_ent.public_bytes(pem))
    return entidad, nombre, ips


def activar_vpn(datos, estado):
    """Prepara la entrada por VPN con la salida de «netbird status --json». Lanza ValueError si no está conectada."""
    try:
        d = json.loads(estado)
        ip, nombre = str(d["netbirdIp"]).split("/")[0], str(d.get("fqdn") or "").lower().rstrip(".")
        if ipaddress.ip_address(ip) not in RED_VPN:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError("NetBird no está conectado en este equipo. Ábrelo, pulsa «Connect» y repite.") from None
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", nombre):
        nombre = ""
    archivo = datos / "certificado" / "vpn.json"
    nuevo = {"ip": ip, "nombre": nombre}
    # Repetirlo con la misma dirección conserva el certificado que ya instaló el Gerente.
    if not (archivo.exists() and json.loads(archivo.read_text()) == nuevo and all(r.exists() for r in rutas_certificado(datos, True))):
        crear_certificado(datos, (ip, nombre))
        archivo.write_text(json.dumps(nuevo))
    return ip, rutas_certificado(datos, True)[2]


def servidor_cifrado(puerto, app, crt, clave, hilos):
    """Servidor HTTPS para la red. El saludo cifrado se hace en el hilo de cada conexión y no al recibirla:
    así una conexión lenta o a medias no detiene a las demás. Además, a quien escribe la dirección sin «https://»
    lo lleva a la entrada cifrada en lugar de cortarle la conexión."""
    from cheroot.server import HTTPConnection
    from cheroot.ssl.builtin import BuiltinSSLAdapter
    from cheroot.wsgi import Server

    class Adaptador(BuiltinSSLAdapter):
        def wrap(self, sock):
            return (self.context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False),
                    {"wsgi.url_scheme": "https", "HTTPS": "on"})

    class Conexion(HTTPConnection):
        saludada = False

        def communicate(self):
            if not self.saludada:
                s = self.socket
                try:
                    s.settimeout(ESPERA_SALUDO)
                    # Se mira el primer byte sin sacarlo: G(ET) o H(EAD) es una petición sin cifrar.
                    if socket.socket.recv(s, 1, socket.MSG_PEEK) in (b"G", b"H"):
                        llevar_a_https(s)
                        return False
                    s.do_handshake()
                    s.settimeout(self.server.timeout)
                except (OSError, ValueError):       # se fue, tardó demasiado o no aceptó el certificado
                    return False
                self.saludada = True
            return super().communicate()

    s = Server(("0.0.0.0", puerto), app, numthreads=hilos, server_name="servidor")
    s.ssl_adapter = Adaptador(str(crt), str(clave))
    s.ConnectionClass = Conexion
    return s


def llevar_a_https(sock):
    base = socket.socket         # por debajo del cifrado, que aquí no empezó
    pedido = b""
    while b"\r\n\r\n" not in pedido and len(pedido) < 16384:
        parte = base.recv(sock, 4096)
        if not parte:
            break
        pedido += parte
    ruta = re.match(rb"(?:GET|HEAD) (/[!-~]*) HTTP/1\.[01]\r\n", pedido)
    sitio = re.search(rb"\r\nHost: *([A-Za-z0-9.-]+(?::\d{1,5})?) *\r\n", pedido, re.I)
    if ruta and sitio:
        base.sendall(sock, b"HTTP/1.1 302 Found\r\nLocation: https://" + sitio[1] + ruta[1]
                     + b"\r\nCache-Control: no-store\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    else:
        base.sendall(sock, b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    base.shutdown(sock, socket.SHUT_WR)


def atender_vpn(app, datos):
    """Segunda entrada, solo para direcciones de la VPN. Escucha siempre, así no importa si la VPN conecta después."""
    crt, clave, _ = rutas_certificado(datos, True)

    def entrada(environ, responder):
        environ["talento.vpn"] = True      # nadie más puede poner esta marca: las cabeceras llegan como HTTP_*
        return app(environ, responder)
    servidor_cifrado(PUERTO_VPN, entrada, crt, clave, 16).start()


def servir(crear_app, datos, puerto, al_iniciar):
    # SQLite suelta el turno en cada fila; con el intervalo normal (5 ms) varios usuarios a la vez se frenan entre sí.
    sys.setswitchinterval(0.0002)
    crt, clave, _ = rutas_certificado(datos)
    https = crt.exists() and clave.exists()
    app = crear_app(datos, https=https, puerto=puerto)
    al_iniciar(app)
    if not https:
        from waitress import serve
        print(f"Abre http://127.0.0.1:{puerto} en este equipo. No cierres esta ventana.\n"
              "Los demás equipos no pueden entrar hasta que abras «Permitir otros equipos» en el menú Inicio (activar-red.bat).", flush=True)
        serve(app, host="127.0.0.1", port=puerto, threads=8, ident=None)
        return
    nombre, ips = direcciones()
    print("Conexión cifrada. Direcciones para los navegadores:", flush=True)
    for d in (nombre, *ips):
        print(f"  https://{d}:{puerto}", flush=True)
    print(f"Para instalarla en otros dispositivos, abre allí http://{(*ips, nombre)[0]}:{puerto + 1}", flush=True)
    vpn = datos / "certificado" / "vpn.json"
    if vpn.exists():
        ip = json.loads(vpn.read_text())["ip"]
        print(f"Por la VPN: https://{ip}:{PUERTO_VPN}", flush=True)
        threading.Thread(target=atender_vpn, args=(app, datos), daemon=True).start()
    print("No cierres esta ventana.", flush=True)
    from waitress import serve
    from .instalador import crear_portal
    threading.Thread(target=serve, args=(crear_portal(app),), daemon=True,
                     kwargs={"host": "0.0.0.0", "port": puerto + 1, "threads": 4, "ident": None}).start()
    s = servidor_cifrado(puerto, app, crt, clave, 24)
    try:
        s.start()
    except KeyboardInterrupt:
        s.stop()
