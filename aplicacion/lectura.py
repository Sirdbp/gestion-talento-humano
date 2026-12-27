"""Lectura de los tres libros de Talento Humano.

leer(ruta) reconoce el libro y devuelve {tipo, registros, avisos, requisitos}. Cada registro es
{clave, fuente, campos}. Los campos son texto; las fechas van como AAAA-MM-DD.
"""
import datetime as dt
import re

import openpyxl

from calculos import normalizar

TIPOS = {"vacantes": "Requisiciones e indicadores de selección", "candidatos": "Control de entrevistas",
         "personal": "Control documental del personal"}
PERFILAMIENTO = ["Acepta", "Rechaza", "Reprogramar"]
ASISTENCIA = ["Asiste", "No asiste"]
SELECCION = ["Seleccionado", "Potencial", "Desfavorable"]
MOTIVOS_VACANTE = ["Reemplazo", "Cargo Nuevo", "Doble Secuencia", "Movimiento Interno"]
ESTADOS_VACANTE = ["Vigente", "Cubierta"]
CATEGORIAS_RETIRO = ["Equipo de Trabajo", "Mejor Oferta", "Cambios del Servicio", "No se Conoce", "Otros"]
ESTADOS_DOC = ["OK", "Pendiente", "Vencido", "No aplica", "Revisar"]

COL_CANDIDATOS = [("fecha_requisicion", "FECHA REQUISICION"), ("fecha_perfilamiento", "FECHA PERFILAMIENTO"),
                  ("fecha_entrevista", "FECHA ENTREVISTA"), ("convocatoria", "CARGO REQUERIDO"),
                  ("condiciones", "CONDICIONES"), ("documento", "ID"), ("nombre", "NOMBRE COMPLETO"),
                  ("celular", "CELULAR"), ("correo", "CORREO"), ("perfilamiento", "STATUS PERFILAMIENTO"),
                  ("rechazo", "RECHAZO OFERTA"), ("asistencia", "STATUS ASISTENCIA"),
                  ("seleccion", "STATUS DE SELECCION"), ("desfavorable", "DESFAVORABLE"),
                  ("observaciones", "OBSERVACIONES")]
COL_VACANTES = [("cargo", "CARGO"), ("fecha_requisicion", "FECHA DE REQUISICION"),
                ("motivo", "MOTIVO DE LA VACANTE"), ("reemplaza", "PERSONA A REEMPLAZAR"),
                ("fecha_apertura", "FECHA DE APERTURA"), ("estado", "ESTADO DE LA VACANTE"),
                ("fecha_cierre", "FECHA DE CIERRE"), ("contratado", "COLABORADOR CONTRATADO"),
                ("fecha_ingreso", "FECHA DE INGRESO"), ("activo", "SIGUE ACTIVO"),
                ("fecha_retiro", "FECHA DE RETIRO"), ("motivo_retiro", "MOTIVO DE RETIRO DETALLE"),
                ("categoria_retiro", "CATEGORIA MOTIVO RETIRO")]
COL_PERSONAL = {"ID": "documento", "FECHA INGRESO": "fecha_ingreso", "NOMBRE": "nombre", "CARGO": "cargo",
                "CELULAR": "celular", "CORREO": "correo", "SERVICIO": "servicio", "SUBSERVICIO": "subservicio",
                "TIPO DE CONTRATO": "contrato", "TIPO": "tipo", "OBSERVACIONES": "observaciones"}


def texto(v):
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, dt.time):
        return v.strftime("%H:%M")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    t = re.sub(r"[^\S\n]+", " ", str(v).replace("_x000D_", ""))
    t = re.sub(r"\s*\n\s*", "\n", t).strip()
    return "" if t in ("#N/A", "#REF!", "#VALUE!", "None") else t


def linea(v):
    return texto(v).replace("\n", " ")


def documento(v):
    t = re.sub(r"[\s.,]", "", linea(v)).upper()
    return t if re.search(r"\d{4}", t) else ""


def leer_fecha(v):
    """AAAA-MM-DD, '' si está vacía, o None si no se entiende."""
    if isinstance(v, dt.datetime):
        d = v.date()
    else:
        t = linea(v)
        if not t or normalizar(t) in ("NA", "N A"):
            return ""
        m = re.fullmatch(r"(\d{1,2})/0?(\d{1,2})/(\d{4})", t)
        try:
            d = dt.date(int(m[3]), int(m[2]), int(m[1]))
        except (TypeError, ValueError):
            return None
    return d.isoformat() if 1990 <= d.year <= 2100 else None


def catalogo(v, opciones):
    """La opción que corresponde, '' si está vacía, o None si no es del catálogo."""
    n = normalizar(linea(v)).replace("REEPROGRAMAR", "REPROGRAMAR")
    if not n:
        return ""
    return next((o for o in opciones if normalizar(o) == n), None)


def frase(v):
    return linea(v).capitalize()


class Lector:
    def __init__(self):
        self.registros, self.avisos, self.vistos = [], [], {}

    def avisar(self, donde, mensaje):
        self.avisos.append(f"{donde}: {mensaje}")

    def fecha(self, v, donde, que):
        f = leer_fecha(v)
        if f is None:
            self.avisar(donde, f"{que} «{linea(v)[:40]}» no es una fecha válida; quedó vacía.")
            return ""
        return f

    def agregar(self, clave, fuente, campos):
        """Las filas iguales se distinguen por su orden de aparición."""
        n = self.vistos[clave] = self.vistos.get(clave, 0) + 1
        self.registros.append({"clave": f"{clave}|{n}", "fuente": fuente, "campos": campos})


def _candidatos(libro, L):
    for h in libro.worksheets:
        if h.sheet_state != "visible":
            continue
        cab = [normalizar(linea(c.value)) for c in h[1]]
        if "STATUS ASISTENCIA" not in cab:
            if any(cab):
                L.avisar(f"Hoja {h.title.strip()}", "no tiene la estructura de entrevistas; no se importó.")
            continue
        col = {k: cab.index(t) for k, t in COL_CANDIDATOS if t in cab}
        disc = cab.index("DISCAPACIDAD") if "DISCAPACIDAD" in cab else None
        # Un encabezado sobrescrito por error se reconoce por su posición.
        for i, (k, t) in enumerate(COL_CANDIDATOS):
            if k not in col:
                pos = col[COL_CANDIDATOS[i - 1][0]] + 1 if i else 0
                if pos >= len(cab) or pos in col.values():
                    raise ValueError(f"En la hoja {h.title.strip()} no se encontró la columna «{t.capitalize()}».")
                col[k] = pos
                L.avisar(f"Hoja {h.title.strip()}, fila 1",
                         f"el título de la columna {t.capitalize()} dice «{linea(h[1][pos].value)[:40]}»; se leyó igual.")
        grupo = {}  # valores de celdas combinadas: valen para todas sus filas
        for m in h.merged_cells.ranges:
            for r in range(m.min_row, m.max_row + 1):
                grupo[(r, m.min_col - 1)] = h.cell(m.min_row, m.min_col).value
        cargo = re.sub(r"\s+", " ", h.title).strip()
        for n, fila in enumerate(h.iter_rows(min_row=2, values_only=True), 2):
            def v(k):
                return grupo.get((n, col[k]), fila[col[k]])
            nombre = linea(v("nombre"))
            if not nombre:
                if documento(v("documento")) or linea(v("celular")):
                    L.avisar(f"{cargo}, fila {n}", "no tiene nombre; no se importó.")
                continue
            donde = f"{cargo}, fila {n} ({nombre[:40]})"
            c = {"cargo": cargo, "nombre": nombre, "documento": documento(v("documento")),
                 "celular": linea(v("celular")), "correo": linea(v("correo")).lower(),
                 "convocatoria": linea(v("convocatoria")), "condiciones": texto(v("condiciones")),
                 "rechazo": frase(v("rechazo")), "desfavorable": frase(v("desfavorable")),
                 "discapacidad": frase(fila[disc]) if disc is not None else ""}
            for k, t in COL_CANDIDATOS[:3]:
                primera = (n, col[k]) not in grupo or fila[col[k]] is not None
                c[k] = L.fecha(v(k), donde, t.capitalize()) if primera else leer_fecha(v(k)) or ""
            obs = [texto(v("observaciones"))]
            sobra = fila[max(col.values()) + 1:]
            obs += [linea(x) for x in sobra if linea(x)]
            for k, ops, t in (("perfilamiento", PERFILAMIENTO, "Perfilamiento"),
                              ("asistencia", ASISTENCIA, "Asistencia"), ("seleccion", SELECCION, "Selección")):
                x = catalogo(v(k), ops)
                if x is None:
                    obs.append(f"{t} en el Excel: {linea(v(k))}")
                    L.avisar(donde, f"{t.lower()} «{linea(v(k))[:40]}» no es una opción conocida; quedó en observaciones.")
                c[k] = x or ""
            c["observaciones"] = "\n".join(x for x in obs if x)
            if c["seleccion"] and c["asistencia"] != "Asiste":
                L.avisar(donde, f"figura como {c['seleccion'].lower()} sin asistencia registrada.")
            elif c["asistencia"] == "Asiste" and c["perfilamiento"] == "Rechaza":
                L.avisar(donde, "rechaza la oferta pero asiste a la entrevista.")
            L.agregar(f"{normalizar(cargo)}|{c['documento'] or normalizar(nombre)}", f"{h.title.strip()}, fila {n}", c)


def _vacantes(h, L):
    f0 = next(i for i in range(1, 11) if "ESTADO DE LA VACANTE" in [normalizar(linea(c.value)) for c in h[i]])
    cab = [normalizar(linea(c.value)) for c in h[f0]]
    faltan = [t for _, t in COL_VACANTES if t not in cab]
    if faltan:
        raise ValueError("En la base de datos de selección falta la columna: " + ", ".join(faltan).lower() + ".")
    for n, fila in enumerate(h.iter_rows(min_row=f0 + 1, values_only=True), f0 + 1):
        d = {k: fila[cab.index(t)] for k, t in COL_VACANTES}
        if not linea(d["cargo"]):
            continue
        donde = f"Vacante de la fila {n} ({linea(d['cargo'])[:40]})"
        c = {"cargo": linea(d["cargo"]), "reemplaza": linea(d["reemplaza"]), "contratado": linea(d["contratado"]),
             "motivo_retiro": frase(d["motivo_retiro"])}
        for k, t in COL_VACANTES:
            if k.startswith("fecha"):
                c[k] = L.fecha(d[k], donde, t.capitalize())
        for k, ops, t in (("motivo", MOTIVOS_VACANTE, "motivo"), ("estado", ESTADOS_VACANTE, "estado"),
                          ("activo", ["Sí", "No"], "¿sigue activo?"), ("categoria_retiro", CATEGORIAS_RETIRO, "categoría de retiro")):
            x = catalogo(d[k], ops)
            if x is None:
                L.avisar(donde, f"{t} «{linea(d[k])[:40]}» no es una opción conocida; quedó vacío.")
            c[k] = x or ""
        c["estado"] = c["estado"] or "Vigente"
        if c["fecha_cierre"] and c["fecha_apertura"] and c["fecha_cierre"] < c["fecha_apertura"]:
            L.avisar(donde, f"se cerró ({c['fecha_cierre']}) antes de abrirse ({c['fecha_apertura']}).")
        if c["estado"] == "Cubierta" and not c["fecha_cierre"]:
            L.avisar(donde, "está cubierta pero no tiene fecha de cierre.")
        if c["activo"] == "No" and not c["fecha_retiro"]:
            L.avisar(donde, "el colaborador se retiró pero falta la fecha; no cuenta en la rotación.")
        if re.search(r"SE DETIENE|CANCELAD", normalizar(c["contratado"])) and c["estado"] == "Cubierta":
            L.avisar(donde, f"figura como cubierta, pero en el contratado dice «{c['contratado'][:60]}».")
        L.agregar(f"{normalizar(c['cargo'])}|{c['fecha_requisicion']}|{normalizar(c['reemplaza'])}",
                  f"{h.title.strip()}, fila {n}", c)


def _estado_doc(v):
    """(estado, nota). Corrige variantes como «ok,», «OKJ», «PDTE» o «PENDIENTE 2024»."""
    t = linea(v)
    n = normalizar(t)
    if not n:
        return "", ""
    if n in ("OK", "OKJ"):
        return "OK", ""
    if n in ("N A", "NA", "NO APLICA"):
        return "No aplica", ""
    if n == "VENCIDO":
        return "Vencido", ""
    if re.match(r"(PENDIENTES?|PEDIENTE|PDTE)\b", n):
        return "Pendiente", t if " " in n else ""
    return "Revisar", t


def _personal(h, L):
    f0 = next(i for i in range(1, 11) if "TIPO DE CONTRATO" in [normalizar(linea(c.value)) for c in h[i]])
    ocultas = {i - 1 for d in h.column_dimensions.values() if d.hidden for i in range(d.min, d.max + 1)}
    basicos, items, previo = {}, [], None
    for i, celda in enumerate(h[f0]):
        t = linea(celda.value)
        n = normalizar(re.sub(r"\([\d,. ]+\)", "", t))
        if i in ocultas:
            previo = None
        elif n in COL_PERSONAL:
            basicos[COL_PERSONAL[n]] = i
        elif n.startswith("FECHA") and previo is not None:
            previo["fecha"], previo["tipo"] = i, "realizado" if "EXAMEN" in n else "vence"
            previo = None
        elif n:
            nombre = re.sub(r"\s+", " ", re.sub(r"\([\d,. ]+\)", "", t)).strip()
            previo = {"nombre": nombre[0].upper() + nombre[1:].lower(), "i": i, "fecha": None, "tipo": ""}
            if n == "EXAMEN PERIODICO":  # la misma celda trae la fecha o el estado
                previo["fecha"], previo["tipo"] = i, "realizado"
            items.append(previo)
    for k in ("documento", "nombre"):
        if k not in basicos:
            raise ValueError(f"En el control documental no se encontró la columna «{k}».")
    fin = max(max(basicos.values()), *(max(x["i"], x["fecha"] or 0) for x in items))
    for n, fila in enumerate(h.iter_rows(min_row=f0 + 1, values_only=True), f0 + 1):
        nombre = linea(fila[basicos["nombre"]])
        if not nombre:
            if documento(fila[basicos["documento"]]):
                L.avisar(f"Control documental, fila {n}",
                         f"el documento {documento(fila[basicos['documento']])} no tiene nombre; no se importó.")
            continue
        donde = f"{nombre[:40]} (fila {n})"
        doc = documento(fila[basicos["documento"]])
        if not doc:
            L.avisar(donde, "no tiene documento de identidad; no se importó.")
            continue
        c = {k: linea(fila[i]) for k, i in basicos.items()}
        c.setdefault("observaciones", "")
        c["documento"], c["correo"] = doc, c.get("correo", "").lower()
        if "fecha_ingreso" in basicos:
            c["fecha_ingreso"] = L.fecha(fila[basicos["fecha_ingreso"]], donde, "Fecha de ingreso")
        c["servicio"] = c.get("servicio", "").replace("_", " ")
        c["observaciones"] = "\n".join(x for x in [c["observaciones"], *map(linea, fila[fin + 1:])] if x)
        for x in items:
            v = fila[x["i"]]
            fecha, nota = "", ""
            if isinstance(v, dt.datetime):
                estado = "OK"
            else:
                estado, nota = _estado_doc(v)
            if x["fecha"] is not None:
                f = fila[x["fecha"]]
                fecha = leer_fecha(f)
                if fecha is None:
                    fecha = ""
                    if _estado_doc(f)[0] == "Revisar":
                        nota = "; ".join(filter(None, [nota, f"Fecha: {linea(f)}" if f is not v else ""]))
            c[f"doc:{x['nombre']}:estado"] = estado
            c[f"doc:{x['nombre']}:fecha"] = fecha
            c[f"doc:{x['nombre']}:nota"] = nota
        if L.vistos.get(doc):
            L.avisar(donde, f"el documento {doc} ya aparece en otra fila; quedaron dos expedientes.")
        L.agregar(doc, f"{h.title.strip()}, fila {n}", c)
    return [(x["nombre"], x["tipo"]) for x in items]


def leer(ruta):
    libro = openpyxl.load_workbook(ruta, data_only=True)
    L, requisitos = Lector(), []

    def hoja_con(titulo):
        return next((h for h in libro.worksheets if h.sheet_state == "visible" and any(
            titulo == normalizar(linea(c.value)) for f in h.iter_rows(max_row=10) for c in f)), None)
    if h := hoja_con("ESTADO DE LA VACANTE"):
        tipo = "vacantes"
        _vacantes(h, L)
    elif hoja_con("STATUS ASISTENCIA"):
        tipo = "candidatos"
        _candidatos(libro, L)
    elif h := hoja_con("TIPO DE CONTRATO"):
        tipo = "personal"
        requisitos = _personal(h, L)
    else:
        raise ValueError("No se reconoce este Excel. Debe ser el control de entrevistas, la base de datos "
                         "de selección o el control documental, con sus títulos de columna.")
    if tipo != "candidatos":
        ocultas = [x.title.strip() for x in libro.worksheets if x.sheet_state != "visible"]
        if ocultas:
            L.avisar("Hojas ocultas", ", ".join(ocultas) + ". No se importaron.")
    if not L.registros:
        raise ValueError("El archivo no tiene registros para importar.")
    return {"tipo": tipo, "registros": L.registros, "avisos": L.avisos, "requisitos": requisitos}


def fusionar(actual, origen, nuevo):
    """Une una fila reimportada con lo que hay en la aplicación.

    Solo cuenta lo que cambió en el Excel desde la última importación. Si el mismo campo también
    se cambió en la aplicación, se conserva el de la aplicación y se informa.
    """
    cambios, choques = {}, []
    for k, v in nuevo.items():
        a, o = actual.get(k, ""), origen.get(k, "")
        if v == o or v == a:
            continue
        if a == o:
            cambios[k] = v
        else:
            choques.append(k)
    return cambios, choques
