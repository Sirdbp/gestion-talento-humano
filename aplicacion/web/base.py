"""Lo común a toda la aplicación: roles, base de datos, permisos y copias de respaldo."""
import datetime as dt
import secrets
import sqlite3
import tempfile
import zipfile
from functools import wraps
from pathlib import Path

from flask import abort, current_app, g, request
from werkzeug.security import generate_password_hash

ROLES = {"jefe": "Coordinador de Recursos Humanos", "director": "Gerente de Talento Humano", "analista": "Analista",
         "administrador": "Administrador", "super": "Superadministrador"}
SOLO_ADMINISTRAN = ("administrador", "super")   # no ven candidatos, expedientes ni informes
CUENTAS = [("coordinador", "Coordinador de Recursos Humanos", "jefe"), ("gerente", "Gerente de Talento Humano", "director"),
           ("analista1", "Analista 1", "analista"), ("analista2", "Analista 2", "analista"),
           ("administrador", "Superadministrador", "super")]
# "director" es el nombre interno del Gerente de Talento Humano y "jefe" el del Coordinador de Recursos Humanos: así las bases ya instaladas siguen sirviendo.
# Qué puede hacer cada rol. Consultar resultados y documentos lo pueden hacer
# todos menos los dos perfiles de administración, que solo entran a su módulo (lo controla acceso.py).
PERMISOS = {
    "importar": {"jefe", "director", "analista"},   # cada uno, los Excel de lo que puede editar
    "gestionar": {"director", "analista"},   # crear y editar candidatos y compromisos, subir archivos
    "vacantes": {"jefe"},                    # crear, editar e importar vacantes
    "solicitar": {"jefe", "director", "analista"},   # pedir una prórroga y elegir la analista responsable
    "prorrogar": {"jefe"},                   # autorizar más plazo para un compromiso
    "informe_gerencial": {"jefe", "director"},   # indicadores completos
    "informe_operativo": {"director", "analista"},   # informe simplificado
    "listas": {"jefe", "analista"},           # menú de vacantes, candidatos y personal, y su descarga en Excel
    "retirar": {"director"},                 # quitar un archivo de un expediente
    # módulo de administración: el Coordinador tiene aquí el mismo alcance que el Administrador
    "administrar": {"super", "administrador", "jefe"},   # entrar al módulo y ver los dispositivos
    "usuarios": {"super", "administrador", "jefe"},   # cuentas de Coordinador, Gerente y Analistas
    "cuentas_admin": {"super"},               # cuentas de Administrador y Superadministrador
    "seguridad": {"super"},                   # clave de los PDF, envío de correos y copias de respaldo
    "auditar": {"super"},
    "rutinas": {"super"},
}
TAREAS = {"gerencial": "Crear informe ejecutivo del mes anterior", "operativo": "Crear informe operativo",
          "respaldo": "Hacer copia de respaldo", "compromisos": "Revisar plazos de compromisos y avisar por correo"}
FRECUENCIAS = ["Diaria", "Semanal", "Mensual"]
TIPOS_ARCHIVO = ["Hoja de vida", "Formato de entrevista", "Prueba técnica", "Prueba psicotécnica", "Otro"]
POR_PAGINA = 100
DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
# Sugerencias de motivos; se suman los que ya estén en uso.
MOTIVOS = {"rechazo": ["No contesta", "Buzon de mensajes", "Contrato", "Horario", "Salario", "Distancia", "Labora"],
           "desfavorable": ["Competencias", "Conocimiento", "Comunicacion", "Actitudinal", "Jefe"]}
INACTIVIDAD = dt.timedelta(minutes=60)


def ahora():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def conectar(datos):
    con = sqlite3.connect(Path(datos) / "talento.db", timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def clave_temporal():
    letras = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(letras) for _ in range(4)) for _ in range(3))


def admitir_roles(con):
    """Las bases anteriores aceptaban menos roles. SQLite no cambia esa regla: hay que rehacer la tabla.
    Quien ya era Administrador pasa a Superadministrador, para que conserve todo lo que podía hacer."""
    sql, = con.execute("SELECT sql FROM sqlite_master WHERE name = 'usuarios'").fetchone()
    if "'super'" in sql:
        return
    con.execute("PRAGMA foreign_keys = OFF")
    con.execute("BEGIN IMMEDIATE")
    con.execute(sql.replace("usuarios", "usuarios_nueva", 1).replace("'analista')", "'analista','administrador')")
                .replace("'administrador')", "'administrador','super')"))
    con.execute("INSERT INTO usuarios_nueva SELECT * FROM usuarios")
    con.execute("UPDATE usuarios_nueva SET rol = 'super' WHERE rol = 'administrador'")
    con.execute("DROP TABLE usuarios")
    con.execute("ALTER TABLE usuarios_nueva RENAME TO usuarios")
    if con.execute("PRAGMA foreign_key_check").fetchone():
        con.rollback()
        raise RuntimeError("No se pudo actualizar la tabla de usuarios. No se cambió nada.")
    con.commit()
    con.execute("PRAGMA foreign_keys = ON")


def preparar(datos):
    """Crea carpetas, base y, la primera vez, las cuentas de los roles que falten. Devuelve las claves nuevas."""
    datos = Path(datos)
    (datos / "archivos").mkdir(parents=True, exist_ok=True)
    secreto = datos / "secreto"
    if not secreto.exists():
        secreto.write_text(secrets.token_hex(32))
        secreto.chmod(0o600)
    con = conectar(datos)
    con.execute("PRAGMA journal_mode = WAL")
    con.executescript((Path(__file__).resolve().parents[1] / "esquema.sql").read_text(encoding="utf-8"))
    admitir_roles(con)
    # Las cuentas iniciales se crean una sola vez. Después se manejan en Administración: una eliminada no debe volver.
    primera = "eliminado" not in {c[1] for c in con.execute("PRAGMA table_info(usuarios)")}
    for tabla, columna in (("usuarios", "eliminado TEXT NOT NULL DEFAULT ''"), ("usuarios", "correo TEXT NOT NULL DEFAULT ''"), ("personal", "analista_id INTEGER REFERENCES usuarios(id)")):
        if columna.split()[0] not in {c[1] for c in con.execute(f"PRAGMA table_info({tabla})")}:
            con.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna}")
    nuevas, hay = [], {r[0] for r in con.execute("SELECT rol FROM usuarios")}
    for usuario, nombre, rol in CUENTAS:
        if primera and rol not in hay:
            clave = clave_temporal()
            con.execute("INSERT INTO usuarios (usuario, nombre, rol, clave) VALUES (?,?,?,?)",
                        (usuario, nombre, rol, generate_password_hash(clave)))
            nuevas.append((ROLES[rol], usuario, clave))
    if not con.execute("SELECT 1 FROM rutinas WHERE tarea = 'compromisos'").fetchone():
        con.execute("INSERT INTO rutinas (tarea, frecuencia, proxima) VALUES ('compromisos', 'Diaria', ?)", (f"{dt.date.today()} 06:00:00",))
    for rol, antes in (("director", "Director"), ("jefe", "Jefe de Talento"), ("super", "Administrador")):
        con.execute("UPDATE usuarios SET nombre = ? WHERE rol = ? AND nombre = ?", (ROLES[rol], rol, antes))
    con.commit()
    con.close()
    return nuevas

class Rutas:
    """Agrupa las rutas de un archivo. Se registran en la aplicación con su nombre corto, sin prefijo."""

    def __init__(self):
        self.pendientes = []

    def _anotar(self, metodo, *a, **k):
        def deco(f):
            self.pendientes.append((metodo, a, k, f))
            return f
        return deco

    def get(self, regla):
        return self._anotar("get", regla)

    def post(self, regla):
        return self._anotar("post", regla)

    def route(self, regla, methods):
        return self._anotar("route", regla, methods=methods)

    def registrar(self, app):
        for metodo, a, k, f in self.pendientes:
            getattr(app, metodo)(*a, **k)(f)


def carpeta():
    """Carpeta de datos de esta instalación."""
    return current_app.config["CARPETA"]


def bd():
    if "bd" not in g:
        g.bd = conectar(carpeta())
    return g.bd


def cerrar(_):
    if "bd" in g:
        g.pop("bd").close()


def filas(sql, *p):
    return bd().execute(sql, p).fetchall()


def una(sql, *p):
    r = bd().execute(sql, p).fetchone()
    if r is None:
        abort(404)
    return r


def anotar(accion, detalle="", entidad="", eid=None, usuario=None):
    bd().execute("INSERT INTO auditoria (fecha, usuario, accion, detalle, entidad, entidad_id)"
                 " VALUES (?,?,?,?,?,?)",
                 (ahora(), usuario or g.usuario["nombre"], accion, detalle, entidad, eid))


def puede(permiso):
    return bool(g.get("usuario")) and g.usuario["rol"] in PERMISOS[permiso]


def requiere(permiso):
    def deco(f):
        @wraps(f)
        def envuelta(*a, **k):
            if not puede(permiso):
                abort(403)
            return f(*a, **k)
        return envuelta
    return deco


def arg(k):
    return request.args.get(k, "").strip()


def respaldo(datos, carpeta):
    """Copia base y archivos. No incluye el secreto de las sesiones: quien tenga la copia podría hacerse pasar por un usuario."""
    datos, carpeta = Path(datos), Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"seleccion-{dt.datetime.now():%Y%m%d-%H%M%S}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        copia = Path(tmp) / "talento.db"
        a, b = conectar(datos), sqlite3.connect(copia)
        a.backup(b)
        b.close()
        a.close()
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copia, "talento.db")
            for f in (datos / "archivos").iterdir():
                z.write(f, f"archivos/{f.name}")
    return destino
