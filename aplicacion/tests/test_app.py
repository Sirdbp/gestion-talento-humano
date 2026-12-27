import datetime as dt
import io
import re
import sys
import zipfile
from pathlib import Path

import openpyxl
import pypdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as m
from web.administracion import correr_pendientes
from web import correo, plazos
from web.base import ahora
from web.plantillas import TIPOS
import calculos as c
import lectura as l

D = dt.datetime
CAB_E = [t for _, t in l.COL_CANDIDATOS]


def guardar(w):
    b = io.BytesIO()
    w.save(b)
    b.seek(0)
    return b


def entrevistas(*filas, cab=CAB_E, combinar=()):
    w = openpyxl.Workbook()
    w.active.title = "CAMILLERO "
    for f in [cab, *(filas or [
        [D(2026, 3, 1), D(2026, 3, 9), D(2026, 3, 10), "CAMILLERO 9AM", "SMLV", 10001, "Ana Paz", 300, "A@X.co", "ACEPTA", None, "ASISTE", "SELECCIONADO", None, None],
        [None, None, None, None, None, "N/A", "Beto Ruiz", 301, None, "RECHAZA", "NO CONTESTA", None, None, None, None],
        [None, None, None, None, None, "10.003", "Caro Sol", 302, None, "REEPROGRAMAR", None, "tal vez", None, None, "ojo"]])]:
        w.active.append(f)
    for r in combinar or ("A2:A4", "B2:B4", "C2:C4", "D2:D4"):
        w.active.merge_cells(r)
    return guardar(w)


def seleccion(*filas):
    w = openpyxl.Workbook()
    w.active.append(["BASE DE DATOS"])
    w.active.append([t for _, t in l.COL_VACANTES])
    for f in filas or [
        ["CAMILLERO (CX)", D(2026, 1, 6), "Reemplazo", "X", D(2026, 1, 6), "Cubierta", D(2026, 1, 21), "Ana Paz", D(2026, 1, 21), "No", D(2026, 3, 1), "contrato", "Mejor Oferta"],
        ["ENFERMERO", D(2026, 1, 6), "Cargo Nuevo", None, D(2026, 1, 6), "Cubierta", D(2026, 3, 2), "Eva", D(2026, 3, 2), "Sí", None, None, None],
        ["ENFERMERO", D(2026, 1, 6), "Cargo Nuevo", None, D(2026, 1, 6), "Vigente", None, None, None, None, None, None, None]]:
        w.active.append(f)
    return guardar(w)


def documental(estado="OK,", vence=None):
    w = openpyxl.Workbook()
    w.active.append(["CONTROL"])
    w.active.append(["ID", "FECHA INGRESO", "NOMBRE ", "CARGO", "SERVICIO", "TIPO DE CONTRATO", "CEDULA (2)", "BLS (21)", "Fecha curso", "OCULTA"])
    w.active.append([10001, D(2026, 1, 21), "ANA PAZ", "CAMILLERO", "CIRUGIA_X", "FIJO", estado, "OK", vence or D(2020, 1, 1), "PENDIENTE"])
    w.active.append([10009, "#N/A", "LUZ SOL", "MEDICO", "URGENCIAS", "FIJO", "PENDIENTE 2024", "N/A", "N/A", None])
    w.active.column_dimensions["J"].hidden = True
    return guardar(w)


@pytest.fixture
def sis(tmp_path):
    claves = {u: k for _, u, k in m.preparar(tmp_path / "datos")}
    return m.crear_app(tmp_path / "datos"), claves, tmp_path / "datos"


class Nav:
    """Un navegador con sesión propia que rellena el testigo de los formularios."""
    def __init__(self, sis, usuario=None, nuevo=True):
        self.c = sis[0].test_client()
        if not nuevo:
            self.post("/entrar", usuario=usuario, clave="clave-larga-1")
        elif usuario:
            k = sis[1][usuario]
            self.post("/entrar", usuario=usuario, clave=k)
            assert "Clave actualizada" in self.post("/mi-clave", actual=k, nueva="clave-larga-1", repetir="clave-larga-1").text
            assert "Correo guardado" in self.post("/mi-correo", correo=usuario + "@empresa.co").text

    def get(self, u):
        return self.c.get(u, follow_redirects=True)

    def post(self, u, **d):
        self.c.get("/entrar?sigue=1")
        with self.c.session_transaction() as s:
            d["csrf"] = s["csrf"]
        return self.c.post(u, data=d, follow_redirects=True, content_type="multipart/form-data")

    def subir(self, archivo, confirmar=True):
        r = self.post("/importar", archivo=(archivo, "libro.xlsx"))
        if not confirmar or r.request.path == "/importar":
            return r
        return self.post(r.request.path)


def sql(sis, q, *p):
    con = m.conectar(sis[2])
    try:
        return [dict(r) for r in con.execute(q, p)]
    finally:
        con.close()


# ---------- cálculos ----------
def test_festivos_2026():
    f = c.festivos(2026)
    assert len(f) == 19 and {dt.date(2026, 1, 12), dt.date(2026, 4, 3), dt.date(2026, 6, 15), dt.date(2026, 7, 13)} <= f
    assert dt.date(2025, 7, 14) not in c.festivos(2025)


def test_dias_habiles():
    assert c.dias_habiles(dt.date(2026, 1, 6), dt.date(2026, 1, 21)) == 10   # el 12 es festivo
    assert c.dias_habiles(dt.date(2026, 1, 6), dt.date(2026, 1, 6)) == 0


def test_situacion_de_documentos():
    hoy = dt.date(2026, 6, 1)
    assert [c.situacion("OK", x, hoy) for x in ("2026-05-31", "2026-06-01", "2026-07-31", "2026-08-01", "")] \
        == ["Vencido", "Por vencer", "Por vencer", "OK", "OK"]
    assert c.situacion("Pendiente", "2020-01-01", hoy) == "Pendiente" and c.situacion("", "", hoy) == "Sin dato"


@pytest.mark.parametrize("t,esperado", [("OK,", "OK"), ("OKJ", "OK"), ("PDTE", "Pendiente"), ("PEDIENTE", "Pendiente"),
                                        ("PENDIENTE 2024", "Pendiente"), ("n/a", "No aplica"), ("VENCIDO", "Vencido"), ("REFUERZO", "Revisar"), (None, "")])
def test_estados_de_documento(t, esperado):
    assert l._estado_doc(t)[0] == esperado


# ---------- importación ----------
def test_entrevistas(sis):
    n = Nav(sis, "analista1")
    r = n.subir(entrevistas(), confirmar=False)
    assert "Control de entrevistas" .lower() in r.text and "Todavía no se ha guardado nada" in r.text
    assert not sql(sis, "SELECT * FROM candidatos")
    n.post(r.request.path)
    a, b, k = sql(sis, "SELECT * FROM candidatos ORDER BY id")
    assert (a["cargo"], a["documento"], a["correo"], a["seleccion"]) == ("CAMILLERO", "10001", "a@x.co", "Seleccionado")
    assert b["documento"] == "" and b["fecha_entrevista"] == "2026-03-10" and b["rechazo"] == "No contesta"
    assert k["documento"] == "10003" and k["perfilamiento"] == "Reprogramar"
    assert k["asistencia"] == "" and k["observaciones"] == "ojo\nAsistencia en el Excel: tal vez"


def test_encabezado_sobrescrito_se_reconoce_por_posicion(sis):
    n = Nav(sis, "analista1")
    r = n.subir(entrevistas(cab=[D(2026, 7, 1), *CAB_E[1:8], "a@b.co", *CAB_E[9:]]), confirmar=False)
    assert "se leyó igual" in r.text
    n.post(r.request.path)
    assert sql(sis, "SELECT correo, fecha_requisicion FROM candidatos")[0] == {"correo": "a@x.co", "fecha_requisicion": "2026-03-01"}


def test_reimportar_respeta_lo_editado_en_la_aplicacion(sis):
    n = Nav(sis, "analista1")
    n.subir(entrevistas())
    a = sql(sis, "SELECT * FROM candidatos WHERE id=1")[0]
    d = {k: a[k] for k in a if k not in ("id", "clave", "origen", "fuente")}
    n.post("/candidato/1", **{**d, "celular": "999", "observaciones": "de la app"})
    fila = [D(2026, 3, 1), D(2026, 3, 9), D(2026, 3, 10), "CAMILLERO 9AM", "SMLV", 10001, "Ana Paz Gil", 555, "A@X.co", "ACEPTA", None, "ASISTE", "SELECCIONADO", None, None]
    r = n.subir(entrevistas(fila, combinar=("A2:A3",)), confirmar=False)
    assert "Cambiados en los dos lados" in r.text and "2 registros de la aplicación no aparecen" in r.text
    n.post(r.request.path)
    a = sql(sis, "SELECT * FROM candidatos WHERE id=1")[0]
    assert (a["nombre"], a["celular"], a["observaciones"]) == ("Ana Paz Gil", "999", "de la app")
    assert len(sql(sis, "SELECT * FROM candidatos")) == 3


def test_vacantes_e_indicadores(sis):
    n = Nav(sis, "coordinador")
    n.subir(seleccion())
    v = [c.vacante(x) for x in sql(sis, "SELECT * FROM vacantes ORDER BY id")]
    assert [x["oportuna"] for x in v] == [True, False, None] and v[0]["temprana"] and v[0]["cargo_base"] == "CAMILLERO"
    i = c.indicadores(v, 2026)
    e = i["meses"][0]
    assert (e["a_tiempo"], e["tarde"], e["total"], e["cubiertas"], e["vigentes"], e["ingresos"], e["tempranas"]) == (1, 1, 3, 2, 1, 1, 1)
    assert i["tardias"] == [("ENFERMERO", 1)] and i["motivos"] == [("Mejor Oferta", 1)]
    assert c.indicadores(v, 2026, 2, 3)["anual"]["total"] == 0 and c.indicadores(v, 2026, 2, 3)["anual"]["ingresos"] == 1
    n.subir(seleccion())
    assert len(sql(sis, "SELECT * FROM vacantes")) == 3


def test_expediente(sis):
    n = Nav(sis, "analista1")
    n.subir(documental())
    e = {(x["personal_id"], x["nombre"]): x for x in sql(sis, "SELECT * FROM expediente JOIN requisitos r ON r.id=requisito_id")}
    assert len(e) == 4   # la columna oculta no se importa
    assert e[1, "Cedula"]["estado"] == "OK" and e[1, "Bls"]["fecha"] == "2020-01-01"
    assert (e[2, "Cedula"]["estado"], e[2, "Cedula"]["nota"]) == ("Pendiente", "PENDIENTE 2024")
    assert "ANA PAZ" in n.get("/personal?situacion=Vencido").text and "LUZ SOL" not in n.get("/personal?situacion=Vencido").text
    q = e[1, "Bls"]["requisito_id"]
    r = n.post(f"/persona/1/requisito/{q}", previo="OK|2020-01-01|", estado="OK", fecha="2099-01-01", nota="",
               archivo=(io.BytesIO(b"%PDF"), "bls.pdf"))
    assert "guardado" in r.text and "bls.pdf" in r.text
    assert "ANA PAZ" not in n.get("/personal?situacion=Vencido").text
    assert "Otra persona cambió" in n.post(f"/persona/1/requisito/{q}", previo="OK|2020-01-01|", estado="Pendiente").text
    n.subir(documental())            # el Excel no cambió: se conserva la fecha nueva
    assert sql(sis, "SELECT fecha FROM expediente WHERE personal_id=1 AND requisito_id=?", q)[0]["fecha"] == "2099-01-01"


def test_archivo_no_reconocido(sis):
    n = Nav(sis, "analista1")
    assert "El contenido no es" in n.subir(io.BytesIO(b"nada")).text
    w = openpyxl.Workbook()
    w.active.append(["x"])
    assert "No se reconoce este Excel" in n.subir(guardar(w)).text
    assert not list((sis[2] / "archivos").iterdir())


# ---------- permisos ----------
TODOS = {"coordinador", "gerente", "analista1", "analista2"}
OPERAN = TODOS - {"coordinador"}
COORDINA = {"coordinador"}
ADMINISTRA = {"administrador", "coordinador"}     # «administrador» es la cuenta inicial, con perfil de Superadministrador
SUPER = {"administrador"}
MATRIZ = [("get", r, {}, TODOS) for r in ("/", "/vacantes", "/candidatos", "/personal", "/informes", "/vacante/1", "/candidato/1",
                                          "/persona/1", "/informe/2", "/informe/2.xlsx", "/informe/2.pdf")] + [
    *(("get", f"/descargar/{q}.xlsx", {}, TODOS - {"gerente"}) for q in ("vacantes", "candidatos", "personal")),
    ("post", "/administracion/clave-pdf", {}, SUPER),
    ("get", "/indicadores", {}, {"coordinador", "gerente"}),
    ("get", "/informe/1", {}, {"coordinador", "gerente"}), ("get", "/informe/1.pdf", {}, {"coordinador", "gerente"}),
    ("post", "/informes", {"tipo": "gerencial", "anio": "2026"}, {"coordinador", "gerente"}),
    ("post", "/informes", {"tipo": "operativo"}, OPERAN),
    ("post", "/vacante/1", {}, COORDINA), ("post", "/vacante/1/cubrir", {}, COORDINA), ("post", "/candidato/1", {}, OPERAN), ("post", "/persona/1", {}, OPERAN),
    ("get", "/vacante/0", {}, COORDINA), ("post", "/candidato/0", {}, OPERAN),
    ("post", "/candidato/1/archivo", {}, OPERAN), ("get", "/persona/1/requisito/1", {}, OPERAN),
    ("post", "/persona/1/requisito/1", {}, OPERAN), ("get", "/importar", {}, TODOS), ("post", "/importar", {}, TODOS),
    ("get", "/importacion/1", {}, TODOS), ("get", "/importacion/1/original", {}, TODOS),
    ("post", "/persona/1/prorroga", {}, TODOS), ("post", "/personal/prorroga", {}, TODOS), ("post", "/persona/1/responsable", {}, TODOS), ("post", "/personal/responsable", {}, TODOS),
    ("get", "/administracion/avisos", {}, SUPER), ("post", "/administracion/avisos", {}, SUPER), ("post", "/administracion/avisos/prueba", {}, SUPER),
    ("get", "/administracion", {}, ADMINISTRA), ("post", "/administracion/respaldo", {}, SUPER),
    ("get", "/administracion/usuarios", {}, ADMINISTRA), ("get", "/administracion/dispositivos", {}, ADMINISTRA), ("get", "/administracion/auditoria", {}, SUPER), ("get", "/administracion/rutinas", {}, SUPER),
    ("post", "/administracion/rutinas", {"accion": "crear", "tarea": "operativo", "frecuencia": "Diaria"}, SUPER)]


def test_permisos_de_cada_usuario(sis):
    navs = {u: Nav(sis, u) for u in sorted(TODOS | {"administrador"})}
    for u, libro in (("analista1", entrevistas()), ("coordinador", seleccion()), ("analista1", documental())):
        navs[u].subir(libro)
    navs["coordinador"].post("/informes", tipo="gerencial", anio="2026", comentario="Análisis propio")
    navs["analista1"].post("/informes", tipo="operativo")
    for metodo, ruta, d, pueden in MATRIZ:
        for u, n in navs.items():
            r = n.get(ruta) if metodo == "get" else n.post(ruta, **d)
            pasa = u in pueden or (u, ruta) == ("administrador", "/")   # su inicio lo lleva a Administración
            assert r.status_code == (200 if pasa else 403), (u, metodo, ruta)
    assert "Informe gerencial" not in navs["analista1"].get("/informes").text
    assert "Análisis propio" in navs["gerente"].get("/informe/1").text
    assert "Guardar" not in navs["coordinador"].get("/candidato/1").text


def test_retirar_archivo_solo_gerente(sis):
    a, d = Nav(sis, "analista1"), Nav(sis, "gerente")
    a.subir(entrevistas())
    a.post("/candidato/1/archivo", tipo="Hoja de vida", archivo=(io.BytesIO(b"%PDF hv"), "hv.pdf"))
    r = Nav(sis, "coordinador").get("/archivo/1")
    assert r.data == b"%PDF hv" and r.headers["Content-Disposition"].startswith("attachment")
    assert "Formato no admitido" in a.post("/candidato/1/archivo", tipo="Otro", archivo=(io.BytesIO(b"x"), "a.html")).text
    assert a.post("/archivo/1/retirar").status_code == 403
    d.post("/archivo/1/retirar")
    assert a.get("/archivo/1").status_code == 404


def test_sin_sesion_y_fuera_de_la_red(sis):
    k = sis[0].test_client()
    for r in ("/", "/vacante/1", "/archivo/1", "/informe/1", "/descargar/personal.xlsx"):
        assert k.get(r).location == "/entrar"
    assert k.get("/entrar", environ_base={"REMOTE_ADDR": "8.8.8.8"}).status_code == 403
    assert k.get("/entrar", environ_base={"REMOTE_ADDR": "192.168.1.20"}).status_code == 200


def test_csrf_bloqueo_y_clave_temporal(sis):
    d, a = Nav(sis, "administrador"), Nav(sis, "analista1")
    d.c.post("/administracion/usuarios", data={"id": 3, "accion": "clave"})
    assert "Vacantes" in a.get("/").text                 # sin testigo no hubo cambio
    t = re.search(r'class="clave">([^<]+)', d.post("/administracion/usuarios", id=3, accion="clave").text)[1]
    assert "Entrar" in a.get("/").text                   # la sesión anterior se cerró
    x = Nav(sis)
    for _ in range(5):
        x.post("/entrar", usuario="analista1", clave="mala")
    assert "Usuario o clave incorrectos" in x.post("/entrar", usuario="analista1", clave=t).text


# ---------- edición, informes y rutinas ----------
def test_edicion_simultanea_y_validacion(sis):
    a, b = Nav(sis, "coordinador"), Nav(sis, "coordinador", nuevo=False)
    d = {"cargo": "MEDICO", "fecha_apertura": "2026-05-04", "estado": "Vigente"}
    a.post("/vacante/0", **d)
    a.post("/vacante/1", **d, version=1, contratado="Uno")
    assert "Otra persona modificó" in b.post("/vacante/1", **d, version=1, contratado="Dos").text
    assert sql(sis, "SELECT contratado FROM vacantes")[0]["contratado"] == "Uno"
    for mal, dice in (({"estado": "Cubierta"}, "necesita fecha de cierre"), ({"estado": "Cubierta", "fecha_cierre": "2026-05-01"}, "anterior a la de apertura"),
                      ({"fecha_apertura": "2026-13-01"}, "Revisa las fechas"), ({"cargo": ""}, "Indica el cargo")):
        assert dice in a.post("/vacante/1", **{**d, **mal}, version=2).text


def test_informe_es_una_foto_fija(sis):
    d, jefe = Nav(sis, "gerente"), Nav(sis, "coordinador")
    jefe.subir(seleccion())
    d.post("/informes", tipo="gerencial", anio="2026")
    antes = d.get("/informe/1").text
    jefe.post("/vacante/0", cargo="MEDICO", fecha_apertura="2026-01-07", estado="Vigente")
    assert d.get("/informe/1").text == antes
    assert d.get("/informe/1.xlsx").status_code == 404   # los gerenciales solo salen en PDF protegido


def texto_pdf(datos, clave=""):
    r = pypdf.PdfReader(io.BytesIO(datos))
    tipo = r.decrypt(clave)
    return r, tipo, " ".join("\n".join(h.extract_text() for h in r.pages).split())


def test_cada_tipo_de_informe_en_pantalla_y_en_pdf(sis):
    g = Nav(sis, "gerente")
    Nav(sis, "coordinador").subir(seleccion())
    for libro in (entrevistas(), documental()):
        g.subir(libro)
    for n, clase in enumerate(TIPOS, 1):
        r = g.post("/informes", tipo="gerencial", clase=clase, anio="2026", desde="1", hasta="6", dirigido="Junta",
                   comentario="Análisis “propio”", recomendaciones="Contratar más")
        assert r.status_code == 200 and TIPOS[clase][0] in r.text and "Dirigido a Junta" in r.text, clase
        _, _, t = texto_pdf(g.get(f"/informe/{n}.pdf").data)
        assert "Junta" in t and "Contratar más" in t and 'Análisis "propio"' in t, clase
    assert "ANA PAZ" in t and "Bls" not in t and "BLS" in t
    assert 'value="compromisos" checked' in g.get(f"/informes?base={n}").text
    assert g.post("/informes", tipo="gerencial", clase="otro", anio="2026").status_code == 404
    g.post("/informes", tipo="gerencial", clase="vacantes", anio="2026", cargo="CAMILLERO")
    assert "ENFERMERO" not in texto_pdf(g.get(f"/informe/{n + 1}.pdf").data)[2]


def test_pdf_solo_para_imprimir(sis):
    g, d = Nav(sis, "gerente"), Nav(sis, "administrador")
    Nav(sis, "coordinador").subir(seleccion())
    g.post("/informes", tipo="gerencial", clase="ejecutivo", anio="2026")
    assert "no es correcta" in d.post("/administracion/clave-pdf", nueva="clave-de-prueba", repetir="clave-de-prueba", actual="x").text
    assert "Clave guardada" in d.post("/administracion/clave-pdf", nueva="clave-de-prueba", repetir="clave-de-prueba", actual="clave-larga-1").text
    datos = g.get("/informe/1.pdf").data
    r, tipo, _ = texto_pdf(datos)
    P = pypdf.constants.UserAccessPermissions
    assert tipo == pypdf.PasswordType.USER_PASSWORD   # se abre sin clave
    assert P.PRINT in r.user_access_permissions
    for no in (P.EXTRACT, P.MODIFY, P.ADD_OR_MODIFY, P.ASSEMBLE_DOC):
        assert no not in r.user_access_permissions
    assert texto_pdf(datos, "clave-de-prueba")[1] == pypdf.PasswordType.OWNER_PASSWORD
    assert not any("clave-de-prueba" in str(f) for t in ("auditoria", "informes") for f in sql(sis, f"SELECT * FROM {t}"))


def test_inicio_y_menu_del_gerente(sis):
    a, g = Nav(sis, "analista1"), Nav(sis, "gerente")
    Nav(sis, "coordinador").subir(seleccion())
    a.subir(documental())
    t = g.get("/").text
    for no in ('href="/vacantes"', 'href="/candidatos"', 'href="/personal"', 'href="/importar"', "Por hacer con candidatos", "por vencer", "Director"):
        assert no not in t, no
    for si in ("Oportunidad", "Cumplimiento", "Rotación temprana", "Vacantes vigentes más antiguas", "Compromisos pendientes", "Compromisos vencidos"):
        assert si in t, si
    t = a.get("/").text
    for si in ('href="/vacantes"', 'href="/candidatos"', 'href="/personal"', 'href="/importar"', ">Compromisos<", "Plazo de los compromisos"):
        assert si in t, si
    assert "Por hacer con candidatos" not in t and ">Personal<" not in t
    assert "Excel</a>" not in g.get("/vacantes").text and "Excel</a>" in a.get("/vacantes").text


def test_una_base_anterior_conserva_la_cuenta_y_cambia_el_nombre(sis):
    con = m.conectar(sis[2])
    con.execute("UPDATE usuarios SET nombre = 'Director', usuario = 'director' WHERE rol = 'director'")
    con.commit()
    con.close()
    assert not m.preparar(sis[2])
    u, = sql(sis, "SELECT * FROM usuarios WHERE rol = 'director'")
    assert (u["nombre"], u["usuario"]) == ("Gerente de Talento Humano", "director")


def test_una_base_de_cuatro_cuentas_recibe_al_administrador(sis):
    a = Nav(sis, "analista1")
    a.subir(entrevistas())
    a.post("/candidato/1/archivo", tipo="Hoja de vida", archivo=(io.BytesIO(b"%PDF hv"), "hv.pdf"))
    con = m.conectar(sis[2])
    con.execute("ALTER TABLE usuarios DROP COLUMN eliminado")      # como una base anterior a la versión 14
    vieja = con.execute("SELECT sql FROM sqlite_master WHERE name = 'usuarios'").fetchone()[0].replace(",'administrador','super'", "")
    con.executescript("PRAGMA foreign_keys = OFF; DELETE FROM usuarios WHERE rol = 'super'; CREATE TABLE copia AS SELECT * FROM usuarios;"
                      f"DROP TABLE usuarios; {vieja}; INSERT INTO usuarios SELECT * FROM copia; DROP TABLE copia;")
    con.close()
    antes = sql(sis, "SELECT * FROM usuarios")
    (rol, usuario, clave), = m.preparar(sis[2])
    assert (rol, usuario) == ("Superadministrador", "administrador") and not m.preparar(sis[2])
    assert sql(sis, "SELECT * FROM usuarios WHERE rol <> 'super'") == [{**x, "eliminado": ""} for x in antes] and len(antes) == 4
    assert "hv.pdf" in a.get("/candidato/1").text   # la sesión y los archivos siguen
    sis[1]["administrador"] = clave
    assert Nav(sis, "administrador").get("/").status_code == 200
    con = m.conectar(sis[2])
    assert not con.execute("PRAGMA foreign_key_check").fetchall() and "REFERENCES usuarios(id)" in con.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'archivos'").fetchone()[0]
    con.close()


def test_rutinas(sis):
    d = Nav(sis, "administrador")
    for t in ("gerencial", "operativo", "respaldo"):
        d.post("/administracion/rutinas", accion="crear", tarea=t, frecuencia="Mensual")
    r = sql(sis, "SELECT * FROM rutinas WHERE tarea = 'gerencial'")[0]
    assert r["proxima"][8:] == "01 06:00:00" and r["proxima"] > ahora()
    correr_pendientes(sis[0])
    assert not sql(sis, "SELECT * FROM informes")
    con = m.conectar(sis[2]); con.execute("UPDATE rutinas SET proxima='2020-01-01 06:00:00'"); con.commit(); con.close()
    correr_pendientes(sis[0]); correr_pendientes(sis[0])
    assert [x["tipo"] for x in sql(sis, "SELECT tipo FROM informes")] == ["gerencial", "operativo"]
    z, = (sis[2].parent / "respaldos").iterdir()
    assert "talento.db" in zipfile.ZipFile(z).namelist() and "secreto" not in zipfile.ZipFile(z).namelist()


def test_exportar_no_crea_formulas(sis):
    a = Nav(sis, "analista1")
    a.post("/candidato/0", cargo="X", nombre="=1+1")
    x = openpyxl.load_workbook(io.BytesIO(a.get("/descargar/candidatos.xlsx").data)).active
    assert "=1+1" in [k.value for k in x["C"]] and all(k.data_type != "f" for f in x for k in f)


# ---------- atajos ----------
def test_guardado_rapido_de_candidato(sis):
    n, jefe = Nav(sis, "analista1"), Nav(sis, "coordinador")
    n.subir(entrevistas())
    r = n.post("/candidato/3/rapido", campo="seleccion", valor="Desfavorable", previo="")
    assert r.json["valores"] == {"seleccion": "Desfavorable", "asistencia": "Asiste"}
    n.post("/candidato/3/rapido", campo="desfavorable", valor="Jefe", previo="")
    assert n.post("/candidato/3/rapido", campo="seleccion", valor="Potencial", previo="").status_code == 409
    assert n.post("/candidato/3/rapido", campo="seleccion", valor="Potencial", previo="Desfavorable").json["valores"]["desfavorable"] == ""
    assert n.post("/candidato/3/rapido", campo="seleccion", valor="Otra", previo="Potencial").status_code == 400
    assert n.post("/candidato/3/rapido", campo="nombre", valor="X", previo="").status_code == 400
    assert jefe.post("/candidato/3/rapido", campo="seleccion", valor="", previo="Potencial").status_code == 403
    x = sql(sis, "SELECT * FROM candidatos WHERE id=3")[0]
    assert (x["asistencia"], x["seleccion"], x["desfavorable"]) == ("Asiste", "Potencial", "")
    assert "data-rapido" in n.get("/candidatos").text and "data-rapido" not in jefe.get("/candidatos").text


def test_guardado_rapido_de_requisito(sis):
    n, jefe = Nav(sis, "analista1"), Nav(sis, "coordinador")
    n.subir(documental())
    q = sql(sis, "SELECT id FROM requisitos WHERE nombre='Bls'")[0]["id"]
    u = f"/persona/1/requisito/{q}/rapido"
    r = n.post(u, campo="fecha", valor="2099-01-01", previo="2020-01-01")
    assert "OK" in r.json["situacion"] and sql(sis, "SELECT fecha FROM expediente WHERE personal_id=1 AND requisito_id=?", q)[0]["fecha"] == "2099-01-01"
    assert n.post(u, campo="fecha", valor="2098-01-01", previo="2020-01-01").status_code == 409
    assert n.post(u, campo="fecha", valor="mañana", previo="2099-01-01").status_code == 400
    assert n.post(u, campo="estado", valor="Pendiente", previo="OK").json["valores"] == {"estado": "Pendiente"}
    assert jefe.post(u, campo="estado", valor="OK", previo="Pendiente").status_code == 403


def test_cubrir_vacante_y_registrar_retiro(sis):
    n, otra = Nav(sis, "coordinador"), Nav(sis, "analista1")
    n.post("/vacante/0", cargo="MEDICO", fecha_apertura="2026-05-04", estado="Vigente", reemplaza="Leo")
    assert otra.post("/vacante/1/cubrir").status_code == 403 and otra.post("/vacante/1/retiro").status_code == 403
    assert "anterior a la de apertura" in n.post("/vacante/1/cubrir", version=1, contratado="Eva", fecha_cierre="2026-05-01").text
    assert "Vacante cubierta" in n.post("/vacante/1/cubrir", version=1, contratado="Eva", fecha_cierre="2026-05-20").text
    assert "Otra persona modificó" in n.post("/vacante/1/retiro", version=1, fecha_retiro="2026-06-01").text
    assert "Retiro registrado" in n.post("/vacante/1/retiro", version=2, fecha_retiro="2026-06-01", categoria_retiro="Otros").text
    v = c.vacante(sql(sis, "SELECT * FROM vacantes")[0])
    assert (v["estado"], v["contratado"], v["fecha_ingreso"], v["reemplaza"], v["temprana"]) == ("Cubierta", "Eva", "2026-05-20", "Leo", True)


def test_de_candidato_a_personal(sis):
    n = Nav(sis, "analista1")
    n.subir(documental())
    n.subir(entrevistas([None, None, None, None, None, 20002, "Nora Gil", 311, "n@x.co", "ACEPTA", None, "ASISTE", "SELECCIONADO", None, None], combinar=("A3:A4",)))
    assert "Crear expediente" in n.get("/candidato/1").text
    t = n.get("/persona/0?candidato=1").text
    assert 'value="Nora Gil"' in t and 'value="20002"' in t
    n.post("/persona/0", nombre="Nora Gil", documento="20002", cargo="MEDICO")
    e = {x["nombre"]: x["estado"] for x in sql(sis, "SELECT nombre, estado FROM expediente JOIN requisitos ON id=requisito_id WHERE personal_id=3")}
    assert e == {"Cedula": "Pendiente", "Bls": "No aplica"}      # como la otra persona con ese cargo
    assert "Crear expediente" not in n.get("/candidato/1").text


def test_agregar_varios_candidatos_seguidos(sis):
    n = Nav(sis, "analista1")
    r = n.post("/candidato/0", cargo="CAMILLERO", nombre="Uno", fecha_entrevista="2026-05-05", convocatoria="Suba 9AM", otro="1")
    assert "como=1" in r.request.url and 'value="Suba 9AM"' in r.text and 'value="Uno"' not in r.text


def test_buscador(sis):
    n = Nav(sis, "coordinador")
    Nav(sis, "analista1").subir(entrevistas())
    assert n.get("/buscar?q=ruiz+BETO").request.path == "/candidato/2"
    assert "Candidatos: 2" in n.get("/buscar?q=1000").text
    assert "No hay personas" in n.get("/buscar?q=zzz").text


def test_tareas_de_candidatos(sis):
    n = Nav(sis, "analista1")
    hoy, ayer = dt.date.today(), dt.date.today() - dt.timedelta(1)
    for nombre, f, a in (("Hoy", hoy, ""), ("Ayer", ayer, ""), ("Vino", ayer, "Asiste")):
        n.post("/candidato/0", cargo="X", nombre=nombre, fecha_entrevista=str(f), perfilamiento="Acepta", asistencia=a)
    for paso, nombre in (("Entrevista hoy", "Hoy"), ("Falta asistencia", "Ayer"), ("Falta resultado", "Vino")):
        assert re.findall(r'/candidato/\d+">(\w+)</a>', n.get("/candidatos?paso=" + paso.replace(" ", "+")).text) == [nombre]


def test_importar_varios_a_la_vez(sis):
    n = Nav(sis, "analista1")
    r = n.post("/importar", archivo=[(entrevistas(), "e.xlsx"), (io.BytesIO(b"x"), "malo.xlsx"), (seleccion(), "s.xlsx"), (documental(), "d.xlsx")])
    assert "s.xlsx: Tu usuario no puede importar" in r.text
    assert "malo.xlsx: El contenido no es" in r.text and "queda 1 archivo" in r.text
    r = n.post(r.request.full_path)
    assert "ontrol documental" in r.text
    assert n.post(r.request.full_path).request.path == "/personal"
    assert len(sql(sis, "SELECT * FROM candidatos")) == 3 and not sql(sis, "SELECT * FROM vacantes")
    assert not list((sis[2] / "archivos").glob("*.json"))


# ---------- plazos, prórrogas y avisos ----------
HOY = dt.date.today()


def ejecutar_sql(sis, q, *p):
    con = m.conectar(sis[2])
    con.execute(q, p)
    con.commit()
    con.close()


def test_un_mes_calendario():
    assert [str(plazos.un_mes_despues(dt.date(*d))) for d in ((2026, 1, 31), (2026, 12, 26), (2028, 1, 30))] == ["2026-02-28", "2027-01-26", "2028-02-29"]


def test_quien_no_asiste_no_sigue_en_seleccion(sis):
    n = Nav(sis, "analista1")
    n.post("/candidato/0", cargo="X", nombre="Ana", asistencia="No asiste", seleccion="Seleccionado")
    n.post("/candidato/0", cargo="X", nombre="Eva", asistencia="Asiste", seleccion="Seleccionado")
    assert [x["seleccion"] for x in sql(sis, "SELECT seleccion FROM candidatos")] == ["", "Seleccionado"]
    assert n.post("/candidato/1/rapido", campo="seleccion", valor="Seleccionado", previo="").status_code >= 400
    assert n.post("/candidato/2/rapido", campo="asistencia", valor="No asiste", previo="Asiste").status_code == 200
    assert sql(sis, "SELECT seleccion FROM candidatos WHERE id = 2")[0]["seleccion"] == ""


def test_compromiso_bloqueado_y_prorroga(sis):
    n, jefe = Nav(sis, "analista1"), Nav(sis, "coordinador")
    n.subir(documental())
    p = sql(sis, "SELECT * FROM plazos WHERE personal_id = 2")[0]
    q, u = p["requisito_id"], f"/persona/2/requisito/{p['requisito_id']}"
    assert (p["creado"], p["limite"]) == (str(HOY), str(plazos.un_mes_despues(HOY)))
    ejecutar_sql(sis, "UPDATE plazos SET limite = ?", str(HOY))
    assert n.post(u + "/rapido", campo="estado", valor="Revisar", previo="Pendiente").status_code == 200   # el último día se puede
    ejecutar_sql(sis, "UPDATE plazos SET limite = ?", str(HOY - dt.timedelta(1)))
    assert n.post(u + "/rapido", campo="estado", valor="OK", previo="Revisar").status_code >= 400
    assert "ya se cumplió" in n.post(u, estado="OK", archivo=(io.BytesIO(b"%PDF x"), "x.pdf")).text
    assert not sql(sis, "SELECT * FROM archivos WHERE entidad = 'personal'")
    e = sql(sis, "SELECT * FROM expediente")
    n.subir(documental("PENDIENTE", D(2030, 1, 1)))
    assert sql(sis, "SELECT * FROM expediente WHERE personal_id = 1 AND fecha = '2030-01-01'") == []
    nueva = str(HOY + dt.timedelta(20))
    d = {"requisito": str(q), "limite": nueva, "motivo": "Espera certificado"}
    for mal in ({"autoriza": "analista1", "clave": "clave-larga-1"}, {"autoriza": "coordinador", "clave": "otra"},
                {"autoriza": "coordinador", "clave": "clave-larga-1", "limite": str(HOY)}, {"autoriza": "coordinador", "clave": "clave-larga-1", "motivo": ""}):
        assert "Prórroga autorizada" not in n.post("/persona/2/prorroga", **{**d, **mal}).text
    assert "Prórroga autorizada" in n.post("/persona/2/prorroga", **d, autoriza="coordinador", clave="clave-larga-1").text
    a = sql(sis, "SELECT * FROM auditoria WHERE accion = 'Prórroga autorizada'")
    assert len(a) == 1 and "Espera certificado" in a[0]["detalle"] and "clave-larga" not in str(sql(sis, "SELECT * FROM auditoria"))
    assert n.post(u + "/rapido", campo="estado", valor="OK", previo="Revisar").status_code == 200
    assert sql(sis, "SELECT cerrado FROM plazos WHERE personal_id = 2")[0]["cerrado"] == str(HOY)
    n.post(u + "/rapido", campo="estado", valor="Pendiente", previo="OK")          # volver a pendiente no regala un mes
    assert sql(sis, "SELECT limite, cerrado FROM plazos WHERE personal_id = 2")[0] == {"limite": nueva, "cerrado": ""}
    # en bloque, solo si la lista no cambió
    assert "La lista cambió" in jefe.post("/personal/prorroga", limite=nueva, motivo="x", autoriza="coordinador", clave="clave-larga-1", cantidad="99").text
    n.subir(documental("PENDIENTE", D(2030, 1, 1)))
    ejecutar_sql(sis, "UPDATE plazos SET limite = ?", str(HOY + dt.timedelta(400)))
    n.subir(documental("PENDIENTE", D(2030, 1, 1)))
    assert sql(sis, "SELECT * FROM expediente WHERE personal_id = 1 AND fecha = '2030-01-01'")    # con plazo, el Excel vuelve a aplicarse


def test_avisos_por_correo_sin_repetir(sis, monkeypatch):
    n, jefe, d = Nav(sis, "analista1"), Nav(sis, "coordinador"), Nav(sis, "administrador")
    Nav(sis, "analista2")
    n.subir(documental())
    salen = []

    def pedir(url, datos, cabeceras):
        salen.append((url, datos.decode()))
        return {"access_token": "t"}
    monkeypatch.setattr(correo, "pedir", pedir)
    ids = {"inquilino": "0" * 8 + "-0000-0000-0000-" + "0" * 12, "cliente": "1" * 8 + "-0000-0000-0000-" + "0" * 12}
    assert "Escribe el secreto" in d.post("/administracion/avisos", **ids, activo="1").text
    assert "prueba enviado" in d.post("/administracion/avisos", **ids, secreto="s3creto-x", activo="1", probar="1").text
    assert "s3creto-x" not in d.get("/administracion/avisos").text + str(sql(sis, "SELECT * FROM auditoria"))
    assert "Escribe el secreto" in d.post("/administracion/avisos", inquilino=ids["cliente"], cliente=ids["cliente"]).text
    assert "queda como responsable de 1 persona" in jefe.post("/persona/2/responsable", analista="4").text

    def correr():
        salen.clear()
        ejecutar_sql(sis, "UPDATE rutinas SET proxima = '2020-01-01 06:00:00'")
        correr_pendientes(sis[0])
        return [(u.split("/users/")[1].split("/")[0], t) for u, t in salen if "sendMail" in u]
    assert correr() == []                                      # falta un mes
    for dias, hito in ((15, 15), (10, None), (8, 8), (0, 0)):
        ejecutar_sql(sis, "UPDATE plazos SET limite = ?", str(HOY + dt.timedelta(dias)))
        ejecutar_sql(sis, "UPDATE avisos SET limite = ?", str(HOY + dt.timedelta(dias)))
        r = correr()
        assert len(r) == (2 if hito is not None else 0), dias
        assert correr() == [], dias
    suyo = next(t for de, t in r if "LUZ SOL" in t)
    assert "analista2@empresa.co" in suyo and "coordinador@empresa.co" in suyo and "analista1@" not in suyo and "vence hoy" in suyo
    # si falla, se reintenta en media hora y no se pierde
    ejecutar_sql(sis, "DELETE FROM avisos")
    monkeypatch.setattr(correo, "pedir", lambda *a: (_ for _ in ()).throw(OSError("sin red")))
    correr()
    t = sql(sis, "SELECT * FROM rutinas WHERE tarea = 'compromisos'")[0]
    assert "Falló" in t["resultado"] and t["proxima"] < str(dt.datetime.now() + dt.timedelta(minutes=31))
    monkeypatch.setattr(correo, "pedir", pedir)
    assert len(correr()) == 2


def test_correo_obligatorio_en_cada_cuenta(sis):
    n, d = Nav(sis, "analista1"), Nav(sis, "administrador")
    u = sql(sis, "SELECT * FROM usuarios WHERE usuario = 'analista1'")[0]
    assert "correo válido" in d.post("/administracion/usuarios", accion="guardar", id=u["id"], usuario="analista1", nombre="Ana", activo="1", correo="").text
    ejecutar_sql(sis, "UPDATE usuarios SET correo = '' WHERE id = ?", u["id"])   # como una cuenta anterior
    assert n.get("/candidatos").request.path == "/mi-correo"
    assert "correo válido" in n.post("/mi-correo", correo="x").text
    assert n.post("/mi-correo", correo="ana@empresa.co").request.path == "/"


def test_una_base_de_la_version_8_se_actualiza(sis):
    n = Nav(sis, "analista1")
    n.subir(documental())
    con = m.conectar(sis[2])
    con.executescript("DROP TABLE plazos; DROP TABLE avisos; DELETE FROM rutinas; ALTER TABLE usuarios DROP COLUMN correo; ALTER TABLE personal DROP COLUMN analista_id;"
                      "UPDATE usuarios SET nombre = 'Jefe de Talento', usuario = 'jefe' WHERE rol = 'jefe'")
    con.close()
    assert m.preparar(sis[2]) == [] == m.preparar(sis[2])
    assert sql(sis, "SELECT usuario, nombre, correo FROM usuarios WHERE rol = 'jefe'") == [{"usuario": "jefe", "nombre": "Coordinador de Recursos Humanos", "correo": ""}]
    sis[0].extensions.pop("plazos_al_dia", None)
    correr_pendientes(sis[0])
    assert {x["limite"] for x in sql(sis, "SELECT limite FROM plazos")} == {str(plazos.un_mes_despues(HOY))}
    assert len(sql(sis, "SELECT * FROM rutinas")) == 1


def test_informe_operativo_con_indicadores(sis):
    Nav(sis, "coordinador").subir(seleccion())
    n = Nav(sis, "analista1")
    t = n.post("/informes", tipo="operativo").text
    assert all(x in t for x in ("Oportunidad", "Cumplimiento", "Rotación"))
    assert "Indicadores" in openpyxl.load_workbook(io.BytesIO(n.get("/informe/1.xlsx").data)).sheetnames


# ---------- módulo de administración ----------
def test_el_coordinador_pasa_de_un_modulo_a_otro(sis):
    n, d = Nav(sis, "coordinador"), Nav(sis, "administrador")
    assert 'href="/administracion"' in n.get("/").text and 'href="/vacantes"' in n.get("/").text
    t = n.get("/administracion").text
    assert 'href="/administracion/usuarios"' in t and 'class="modulos"' in t
    assert 'class="modulos"' not in d.get("/administracion").text and d.get("/candidatos").status_code == 403


def test_administracion_separada(sis):
    d = Nav(sis, "administrador")
    assert d.get("/").request.path == "/administracion"
    assert 'href="/candidatos"' not in d.get("/mi-clave").text
    for u in ("gerente", "analista1"):
        assert "/administracion" not in Nav(sis, u).get("/").text
    t = d.get("/administracion").text
    assert "Ninguna" in t and 'href="/candidatos"' not in t
    assert "Copia guardada" in d.post("/administracion/respaldo").text
    assert "Ninguna" not in d.get("/administracion").text
    t = d.get("/administracion/auditoria?accion=Copia+de+respaldo").text
    assert t.count("<tr>") == 2


def test_inicio_muestra_indicadores_segun_el_rol(sis):
    n, jefe = Nav(sis, "analista1"), Nav(sis, "coordinador")
    jefe.subir(seleccion())
    assert "anillo" not in n.get("/").text and "anillo" in jefe.get("/").text


# ---------- seguridad ----------
def test_salir_invalida_copias_de_la_cookie(sis):
    n = Nav(sis, "coordinador")
    robada = n.c.get_cookie("seleccion").value
    n.post("/salir")
    x = sis[0].test_client()
    x.set_cookie("seleccion", robada)
    assert x.get("/").location == "/entrar"


def test_la_sesion_dura_como_maximo_diez_horas(sis):
    n = Nav(sis, "coordinador")
    with n.c.session_transaction() as s:
        s["desde"] -= 10 * 3600 + 1
    assert n.c.get("/").location == "/entrar"


def test_limite_de_intentos_por_equipo(sis):
    x = Nav(sis)
    for i in range(20):
        assert x.post("/entrar", usuario=f"nadie{i}", clave="mala").status_code == 200
    assert x.post("/entrar", usuario="coordinador", clave=sis[1]["coordinador"]).status_code == 429
    assert sql(sis, "SELECT fallos FROM usuarios WHERE usuario='coordinador'")[0]["fallos"] == 0


def test_claves_faciles_rechazadas(sis):
    n = Nav(sis, "analista1")
    for mala in ("analista1-2026", "1234567890", "aaaaaaaaaaaa", "corta"):
        assert "Clave actualizada" not in n.post("/mi-clave", actual="clave-larga-1", nueva=mala, repetir=mala).text, mala


def test_archivo_disfrazado(sis):
    a = Nav(sis, "analista1")
    a.subir(entrevistas())
    r = a.post("/candidato/1/archivo", tipo="Otro", archivo=(io.BytesIO(b"<script>alert(1)</script>"), "hv.pdf"))
    assert "El contenido no es" in r.text and not sql(sis, "SELECT * FROM archivos")


def test_excel_que_crece_al_abrirse(sis, monkeypatch):
    from web import archivos
    monkeypatch.setattr(archivos, "MAX_DESCOMPRIMIDO", 100)
    assert "demasiado grande" in Nav(sis, "analista1").subir(entrevistas()).text


def test_cabeceras_y_cookie(sis):
    r = sis[0].test_client().get("/entrar")
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert "HttpOnly" in r.headers["Set-Cookie"] and "SameSite=Strict" in r.headers["Set-Cookie"]
    assert "Secure" in m.crear_app(sis[2], https=True).test_client().get("/entrar").headers["Set-Cookie"]


# ---------- instalación en dispositivos ----------
def test_instalador_publico_sin_datos(sis):
    k = sis[0].test_client()
    mf = k.get("/manifiesto.webmanifest")
    assert mf.json["display"] == "standalone" and all(k.get(i["src"]).status_code == 200 for i in mf.json["icons"])
    assert k.get("/sw.js").mimetype == "text/javascript" and "Instalar" in k.get("/instalar").text
    assert k.get("/certificado.crt").status_code == 404
    assert k.get("/instalar", environ_base={"REMOTE_ADDR": "8.8.8.8"}).status_code == 403


def test_portal_solo_entrega_guia_y_certificado(tmp_path):
    pytest.importorskip("cryptography"), pytest.importorskip("segno")
    from web.instalador import crear_portal
    from web.servidor import crear_certificado
    m.preparar(tmp_path / "datos")
    crear_certificado(tmp_path / "datos")
    app = m.crear_app(tmp_path / "datos", https=True)
    p = crear_portal(app).test_client()
    r = p.get("/", base_url="http://localhost:8081")
    assert "https://localhost:8080/instalar" in r.text and "Android" in r.text
    assert "malo.com" not in p.get("/", base_url="http://malo.com:8081").text
    c = p.get("/certificado.crt")
    assert c.mimetype == "application/x-x509-ca-cert" and b"PRIVATE" not in c.data
    assert p.get("/candidatos").location == "/" and p.get("/entrar").location == "/"
    assert p.get("/", environ_base={"REMOTE_ADDR": "8.8.8.8"}).status_code == 403


def test_entrada_por_vpn(tmp_path, monkeypatch):
    pytest.importorskip("cryptography"), pytest.importorskip("cheroot")
    import json
    import socket
    import ssl
    import threading
    import time
    import urllib.request
    from web import servidor
    datos = tmp_path / "datos"
    m.preparar(datos)
    servidor.crear_certificado(datos)
    red = [r.read_bytes() for r in servidor.rutas_certificado(datos)]
    for mal in ("", "{}", '{"netbirdIp": ""}', '{"netbirdIp": "192.168.1.5/24"}', '{"netbirdIp": "x"}'):
        with pytest.raises(ValueError, match="no está conectado"):
            servidor.activar_vpn(datos, mal)
    estado = json.dumps({"netbirdIp": "100.92.1.2/16", "fqdn": "servidor.netbird.cloud"})
    ip, entidad = servidor.activar_vpn(datos, estado)
    antes = entidad.read_bytes()
    assert ip == "100.92.1.2" and servidor.activar_vpn(datos, estado)[1].read_bytes() == antes and b"PRIVATE" not in antes
    assert red == [r.read_bytes() for r in servidor.rutas_certificado(datos)]     # el de la red local no cambia
    app = m.crear_app(datos, https=True)
    c = app.test_client()
    for desde, vpn, estado in (("100.92.7.7", True, 200), ("100.92.7.7", False, 403), ("192.168.1.9", True, 403), ("8.8.8.8", True, 403), ("192.168.1.9", False, 200)):
        assert c.get("/entrar", environ_base={"REMOTE_ADDR": desde, "talento.vpn": vpn}).status_code == estado, (desde, vpn)
    assert c.get("/entrar", environ_base={"REMOTE_ADDR": "100.92.7.7"}, headers={"talento.vpn": "1"}).status_code == 403
    assert c.get("/certificado.crt", environ_base={"REMOTE_ADDR": "100.92.7.7", "talento.vpn": True}).data == antes
    # conexión cifrada real, con el certificado comprobado y en otra dirección de prueba
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(servidor, "PUERTO_VPN", s.getsockname()[1])
    monkeypatch.setattr("web.acceso.RED_VPN", servidor.ipaddress.ip_network("127.0.0.0/8"))
    servidor.crear_certificado(datos, ("127.0.0.1", ""))
    threading.Thread(target=servidor.atender_vpn, args=(app, datos), daemon=True).start()
    seguro = ssl.create_default_context(cafile=str(entidad))
    for _ in range(50):
        try:
            r = urllib.request.urlopen(f"https://127.0.0.1:{servidor.PUERTO_VPN}/entrar", context=seguro)
            break
        except OSError:
            time.sleep(0.1)
    assert r.status == 200
    # varias conexiones a medias no detienen a las demás
    mudas = [socket.create_connection(("127.0.0.1", servidor.PUERTO_VPN)) for _ in range(5)]
    mudas[0].sendall(b"\x16\x03")
    antes = time.time()
    assert urllib.request.urlopen(f"https://127.0.0.1:{servidor.PUERTO_VPN}/entrar", context=seguro).status == 200
    assert time.time() - antes < 2
    for s in mudas:
        s.close()
    # quien escribe la dirección sin «https://» llega a la entrada cifrada, y el servidor sigue atendiendo
    import http.client

    def sin_cifrar(metodo, ruta, **k):
        h = http.client.HTTPConnection("127.0.0.1", servidor.PUERTO_VPN, timeout=5)
        h.request(metodo, ruta, **k)
        return h.getresponse()
    r = sin_cifrar("GET", "/entrar?a=1")
    assert (r.status, r.getheader("Location")) == (302, f"https://127.0.0.1:{servidor.PUERTO_VPN}/entrar?a=1")
    assert sin_cifrar("GET", "/", headers={"Host": "malo/@x"}).status == 400
    try:
        assert sin_cifrar("POST", "/entrar", body="clave=x").status == 400     # nunca se acepta sin cifrar
    except (OSError, http.client.HTTPException):
        pass
    assert urllib.request.urlopen(f"https://127.0.0.1:{servidor.PUERTO_VPN}/entrar", context=seguro).status == 200


def test_bienvenida_una_vez_por_equipo(sis):
    c = sis[0].test_client()
    assert "Te damos la bienvenida" in c.get("/entrar").text and 'name="clave"' not in c.get("/entrar").text
    r = c.get("/entrar?sigue=1")
    assert 'name="clave"' in r.text and "HttpOnly" in next(x for x in r.headers.getlist("Set-Cookie") if x.startswith("bienvenida="))
    assert 'name="clave"' in c.get("/entrar").text                       # ya no vuelve a salir
    otro = sis[0].test_client()                                          # un aviso nunca queda tapado por la bienvenida
    r = otro.post("/entrar", data={"usuario": "x", "clave": "y"}, follow_redirects=True)
    assert 'role="status">La página había caducado' in r.text and 'name="clave"' in r.text
    for logo in ("logo.svg", "logo-corto.svg"):
        assert c.get(f"/static/{logo}").status_code == 200


def test_crear_modificar_y_eliminar_cuentas(sis):
    u, d, jefe, n = "/administracion/usuarios", Nav(sis, "administrador"), Nav(sis, "coordinador"), Nav(sis, "analista1")
    base = {"accion": "crear", "usuario": "nueva.a", "nombre": "Nora Paz", "correo": "nora@empresa.co", "rol": "analista"}
    for mal, dice in (({"rol": "dios"}, "Elige el perfil"), ({"usuario": "a b"}, "sin espacios"), ({"correo": "x"}, "correo válido"),
                      ({"usuario": "ANALISTA1"}, "ya existe"), ({"nombre": "analista 1"}, "con ese nombre")):
        r = d.post(u, **{**base, **mal}).text
        assert dice in r and 'class="clave"' not in r, mal
    assert n.post(u, **base).status_code == 403 and len(sql(sis, "SELECT * FROM usuarios")) == 5
    t = re.search(r'class="clave">([^<]+)', d.post(u, **base).text)[1]
    x = Nav(sis)
    x.post("/entrar", usuario="nueva.a", clave=t)
    assert "Clave actualizada" in x.post("/mi-clave", actual=t, nueva="clave-larga-1", repetir="clave-larga-1").text
    assert x.get("/candidatos").status_code == 200 and x.get(u).status_code == 403
    id_ = sql(sis, "SELECT id FROM usuarios WHERE usuario = 'nueva.a'")[0]["id"]
    x.subir(documental())
    d_ = {"id": id_, "usuario": "nueva.a", "nombre": "Nora Paz", "correo": "nora@empresa.co", "activo": "1"}
    assert "queda como responsable" in jefe.post("/persona/2/responsable", analista=id_).text
    assert "Pásalas a otra" in d.post(u, **d_, accion="guardar", rol="director").text
    # eliminar: con la clave propia y diciendo quién sigue con sus personas
    e = {"accion": "eliminar", "id": id_, "mi_clave": "clave-larga-1"}
    assert "Tu clave no es correcta" in d.post(u, **{**e, "mi_clave": "otra"}).text
    assert "Elige quién sigue" in d.post(u, **e).text and "Elige quién sigue" in d.post(u, **e, pasa=id_).text
    assert x.get("/candidatos").status_code == 200
    assert "Se eliminó la cuenta" in d.post(u, **e, pasa=3).text
    assert sql(sis, "SELECT analista_id FROM personal WHERE id = 2")[0]["analista_id"] == 3
    assert "Entrar" in x.get("/").text                                       # su sesión se cerró
    assert "incorrectos" in x.post("/entrar", usuario="nueva.a", clave="clave-larga-1").text
    assert "Nora Paz" in n.get("/importar").text and "Nora Paz" not in d.get(u).text
    assert "Nora Paz" in str(sql(sis, "SELECT * FROM auditoria WHERE accion = 'Cuenta eliminada'"))
    assert d.post(u, **e).status_code == 404 and d.post(u, **{**d_, "accion": "clave"}).status_code == 404
    assert 'class="clave"' in d.post(u, **base).text                          # el usuario queda libre
    # nadie se elimina ni se cambia el perfil a sí mismo, así que siempre queda quien administre
    yo = sql(sis, "SELECT * FROM usuarios WHERE usuario = 'administrador'")[0]
    assert "tu propia cuenta" in d.post(u, accion="eliminar", id=yo["id"], mi_clave="clave-larga-1").text
    d.post(u, accion="guardar", id=yo["id"], usuario="administrador", nombre="Administrador", correo="a@b.co", rol="analista")
    assert sql(sis, "SELECT rol, activo FROM usuarios WHERE id = ?", yo["id"])[0] == {"rol": "super", "activo": 1}
    # una cuenta inicial eliminada no vuelve al actualizar
    g_ = sql(sis, "SELECT id FROM usuarios WHERE rol = 'director'")[0]["id"]
    assert "Se eliminó" in jefe.post(u, accion="eliminar", id=g_, mi_clave="clave-larga-1").text
    assert not m.preparar(sis[2])


def test_superadministrador_y_administrador(sis):
    u, s, jefe = "/administracion/usuarios", Nav(sis, "administrador"), Nav(sis, "coordinador")
    def crear(quien, usuario, rol):
        return quien.post(u, accion="crear", usuario=usuario, nombre="Cuenta " + usuario, correo=usuario + "@empresa.co", rol=rol).text
    clave = lambda t: re.search(r'class="clave">([^<]+)', t)[1]
    sis[1]["admin1"] = clave(crear(s, "admin1", "administrador"))
    x = Nav(sis)
    x.post("/entrar", usuario="admin1", clave=sis[1]["admin1"])
    x.post("/mi-clave", actual=sis[1]["admin1"], nueva="clave-larga-1", repetir="clave-larga-1")
    # el Administrador entra a su módulo, a cuentas y a dispositivos; nada más
    for ruta, codigo in ((u, 200), ("/administracion", 200), ("/administracion/dispositivos", 200), ("/administracion/avisos", 403), ("/administracion/rutinas", 403),
                         ("/administracion/auditoria", 403), ("/candidatos", 403), ("/informes", 403), ("/personal", 403)):
        assert x.get(ruta).status_code == codigo, ruta
        assert s.get(ruta).status_code == (403 if ruta in ("/candidatos", "/informes", "/personal") else 200), ruta
    assert "Actividad reciente" not in x.get("/administracion").text and "Clave de protección" not in x.get("/administracion").text
    assert x.post("/administracion/respaldo").status_code == x.post("/administracion/clave-pdf").status_code == 403
    assert 'class="clave"' in crear(x, "ana3", "analista")
    # ni él ni el Coordinador tocan las cuentas de administración, ni pueden crearlas o convertirse en una
    ids = {r["usuario"]: r["id"] for r in sql(sis, "SELECT id, usuario FROM usuarios")}
    for quien, propia in ((x, "admin1"), (jefe, "coordinador")):
        for rol in ("super", "administrador"):
            assert "Elige el perfil" in crear(quien, "otra", rol)
            quien.post(u, accion="guardar", id=ids["ana3"], usuario="ana3", nombre="Ana 3", correo="a@b.co", activo="1", rol=rol)
            quien.post(u, accion="guardar", id=ids[propia], usuario=propia, nombre=propia, correo="a@b.co", rol=rol)
        for accion in ("guardar", "clave", "eliminar"):
            assert quien.post(u, accion=accion, id=ids["administrador"], mi_clave="clave-larga-1").status_code == 403
    assert jefe.post(u, accion="clave", id=ids["admin1"]).status_code == 403
    assert {r["usuario"]: r["rol"] for r in sql(sis, "SELECT usuario, rol FROM usuarios")} == {
        "coordinador": "jefe", "gerente": "director", "analista1": "analista", "analista2": "analista", "administrador": "super", "admin1": "administrador", "ana3": "analista"}
    assert "Se eliminó" in s.post(u, accion="eliminar", id=ids["admin1"], mi_clave="clave-larga-1").text


def test_el_administrador_anterior_pasa_a_superadministrador(sis):
    a = Nav(sis, "administrador")
    con = m.conectar(sis[2])
    con.execute("ALTER TABLE usuarios DROP COLUMN eliminado")      # como la versión 13
    vieja = con.execute("SELECT sql FROM sqlite_master WHERE name = 'usuarios'").fetchone()[0].replace(",'super'", "")
    con.executescript("PRAGMA foreign_keys = OFF; UPDATE usuarios SET nombre = 'Administrador' WHERE rol = 'super'; CREATE TABLE copia AS SELECT * FROM usuarios;"
                      f"UPDATE copia SET rol = 'administrador' WHERE rol = 'super'; DROP TABLE usuarios; {vieja}; INSERT INTO usuarios SELECT * FROM copia; DROP TABLE copia;")
    con.close()
    assert not m.preparar(sis[2]) and not m.preparar(sis[2])
    r, = sql(sis, "SELECT nombre, rol FROM usuarios WHERE usuario = 'administrador'")
    assert r == {"nombre": "Superadministrador", "rol": "super"} and len(sql(sis, "SELECT * FROM usuarios")) == 5
    assert a.get("/administracion/avisos").status_code == 200      # la misma sesión y la misma clave


def test_prueba_de_correo_con_google(sis, monkeypatch):
    s, n, u, salen = Nav(sis, "administrador"), Nav(sis, "analista1"), "/administracion/avisos/prueba", []

    class Google:
        def __init__(self, servidor, puerto, timeout): assert (servidor, puerto) == ("smtp.gmail.com", 587)
        def __enter__(self): self.tls = False; return self
        def __exit__(self, *a): pass
        def starttls(self, context): self.tls = context.check_hostname
        def login(self, de, clave):
            assert self.tls                                # la clave nunca sale sin cifrar
            if clave != "abcdefghijklmnop":
                raise correo.smtplib.SMTPAuthenticationError(535, b"no")
        def send_message(self, m): salen.append(m)
    monkeypatch.setattr(correo.smtplib, "SMTP", Google)
    d = {"de": "3", "para": "recibe@example.com", "clave_google": "abcd efgh ijkl mnop"}
    assert "No hay compromisos" in s.post(u, **d).text
    n.subir(documental())
    for mal, dice in (({"para": "a@x.co, b@x.co"}, "una sola dirección"), ({"de": "1"}, "Elige una cuenta"), ({"clave_google": "mala"}, "no aceptó la contraseña")):
        assert dice in s.post(u, **{**d, **mal}).text and not salen, mal
    r = s.post(u, **d).text
    assert "Google aceptó" in r and len(salen) == 1
    m_, texto = salen[0], salen[0].get_content()
    assert (m_["From"], m_["To"]) == ("analista1@empresa.co", "recibe@example.com") and m_["Subject"].startswith("[Prueba]")
    assert "Ana P." in texto and "PAZ" not in texto.upper() and "10001" not in texto and "Hay 2 compromisos" in texto
    assert not sql(sis, "SELECT * FROM avisos") and not (sis[2] / "correo.json").exists()
    todo = r + str(sql(sis, "SELECT * FROM auditoria"))
    assert "abcd" not in todo and "Correo de prueba enviado" in todo
    ejecutar_sql(sis, "UPDATE plazos SET limite = ?", str(HOY + dt.timedelta(14)))
    assert "No hay compromisos" in s.post(u, **d).text and len(salen) == 1


def test_no_se_abre_dos_veces(sis, monkeypatch, capsys):
    import app as orden
    from web import servidor
    abiertas = []
    monkeypatch.setenv("DATOS", str(sis[2]))
    monkeypatch.setattr(orden, "servir", lambda *a: abiertas.append("servidor"))
    monkeypatch.setattr(orden.webbrowser, "open", abiertas.append)
    with servidor.socket.create_server(("127.0.0.1", 0)) as s:
        monkeypatch.setenv("PUERTO", str(s.getsockname()[1]))
        with pytest.raises(SystemExit, match="ya está abierta"):
            orden.principal(["servir"])
        orden.principal(["abrir"])
        assert abiertas == [f"http://127.0.0.1:{s.getsockname()[1]}"]
    with pytest.raises(SystemExit, match="cerrada"):
        orden.principal(["abrir"])
    orden.principal(["servir"])
    assert abiertas[1:] == ["servidor"]


def test_traslado_a_otro_servidor(sis, tmp_path, monkeypatch):
    from web import traslado
    a = Nav(sis, "analista1")
    a.subir(entrevistas())
    a.subir(documental())
    a.post("/candidato/1/archivo", tipo="Hoja de vida", archivo=(io.BytesIO(b"%PDF hv"), "hv.pdf"))
    (sis[2] / "clave-pdf").write_text("p")
    ejecutar_sql(sis, "UPDATE plazos SET limite = '2099-01-01'")
    antes, usuarios, plazos_ = traslado.conteos(sis[2]), sql(sis, "SELECT * FROM usuarios"), sql(sis, "SELECT * FROM plazos")
    monkeypatch.setattr(traslado, "TROZO", 1000)                        # muchos trozos
    archivo, clave = traslado.empacar(sis[2], tmp_path / "usb")
    crudo = archivo.read_bytes()
    assert b"ANA PAZ" not in crudo and b"SQLite" not in crudo and "otro servidor" in traslado.aviso(sis[2])
    nuevo = tmp_path / "otro" / "datos"
    m.preparar(nuevo)
    for mal, clave_mala in ((archivo, "aaaa-bbbb"), (tmp_path / "nada", clave)):
        with pytest.raises(ValueError):
            traslado.recibir(nuevo, mal, clave_mala)
    for roto in (crudo[:-1016], crudo[:200] + bytes([crudo[200] ^ 1]) + crudo[201:], crudo[:43 + 1016] + crudo[43 + 2032:]):
        (tmp_path / "roto").write_bytes(roto)
        with pytest.raises(ValueError):
            traslado.recibir(nuevo, tmp_path / "roto", clave)
    assert traslado.conteos(nuevo)[0][1] == 0
    assert traslado.recibir(nuevo, archivo, clave.upper().replace("-", " ")) == antes
    otro = (m.crear_app(nuevo), {}, nuevo)
    assert sql(otro, "SELECT * FROM usuarios") == usuarios and sql(otro, "SELECT * FROM plazos") == plazos_
    assert (nuevo / "clave-pdf").read_text() == "p" and not (nuevo / "trasladado.txt").exists()
    assert (nuevo / "secreto").read_text() != (sis[2] / "secreto").read_text()
    b = Nav(otro, "analista1", nuevo=False)                              # la misma clave de siempre
    assert b.get("/archivo/1").data == b"%PDF hv"
    assert len(list((nuevo.parent / "respaldos").glob("antes-del-traslado-*"))) == 1
    with pytest.raises(ValueError, match="ya tiene datos"):
        traslado.recibir(nuevo, archivo, clave)
