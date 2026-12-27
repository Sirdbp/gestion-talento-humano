"""Tipos de informe y su contenido.

Cada informe es una lista de bloques, que la pantalla (_bloques.html) y el PDF (pdf.py) dibujan igual:
  {"t": "cifras", "datos": [[texto, valor]]}
  {"t": "tabla", "titulo", "nota", "cab": [[texto, clase]], "filas", "total"}   clase: "", "n", "pct" o "fecha"
  {"t": "barras", "titulo", "nota", "datos": [[texto, cantidad]]}
"""
import datetime as dt

import calculos
from .base import filas
from .consultas import expedientes, todas_vacantes
from .formato import num, titulo as legible

# clave: (nombre, qué contiene, si usa el periodo)
TIPOS = {
    "ejecutivo": ("Informe ejecutivo de selección", "Los tres indicadores, retiros y resultados de la selección.", True),
    "oportunidad": ("Informe de oportunidad", "Vacantes cubiertas a tiempo, mes a mes, y cargos con más demora.", True),
    "cumplimiento": ("Informe de cumplimiento", "Vacantes solicitadas, cubiertas y vigentes, por mes y por cargo.", True),
    "rotacion": ("Informe de rotación", "Retiros tempranos, por mes y por cargo, y motivos de retiro.", True),
    "candidatos": ("Informe de candidatos", "Del contacto a la selección, por cargo, y motivos de rechazo.", True),
    "comparativo": ("Informe comparativo anual", "Los indicadores frente a los mismos meses del año anterior.", True),
    "vacantes": ("Informe de vacantes vigentes", "Vacantes abiertas hoy y días hábiles que llevan.", False),
    "compromisos": ("Informe de compromisos", "Compromisos vencidos, por vencer y pendientes hoy, por servicio.", False),
}
INDICADORES = [("oportunidad", "Oportunidad"), ("cumplimiento", "Cumplimiento"), ("rotacion", "Rotación temprana")]
MAX_DETALLE = 40


def pct(x):
    return "—" if x is None else f"{num(x)} %"


def cifras(*datos):
    return {"t": "cifras", "datos": [list(d) for d in datos]}


def tabla(titulo, cab, cuerpo, nota="", total=False):
    return {"t": "tabla", "titulo": titulo, "nota": nota, "cab": cab, "filas": cuerpo, "total": total}


def barras(titulo, nota, datos, tope=12):
    datos = [list(d) for d in datos]
    if len(datos) > tope:
        datos = datos[:tope] + [["Otros", sum(d[1] for d in datos[tope:])]]
    return {"t": "barras", "titulo": titulo, "nota": nota, "datos": datos}


def mensual(i, clave):
    cols, nota = {
        "oportunidad": ([("a_tiempo", "A tiempo"), ("tarde", "Tardías")],
                        f"Vacantes cubiertas en {calculos.META_DIAS} días hábiles o menos, sobre las cubiertas. Por mes de apertura."),
        "cumplimiento": ([("total", "Solicitadas"), ("cubiertas", "Cubiertas"), ("vigentes", "Vigentes")],
                         "Vacantes cubiertas sobre las solicitadas. Por mes de apertura."),
        "rotacion": ([("ingresos", "Ingresos"), ("tempranas", "Retiros tempranos")],
                     f"Retiros a los {calculos.ROTACION_DIAS} días o menos del ingreso, sobre los ingresos. Por mes de ingreso."),
    }[clave]
    nombre = dict(INDICADORES)[clave]
    return tabla(nombre, [["Mes", ""], *([t, "n"] for _, t in cols), [nombre, "pct"]],
                 [[m["mes"], *(m[k] for k, _ in cols), m[clave]] for m in [*i["meses"], i["anual"]]], nota, True)


def por_cargo(vacantes, anio, desde, hasta, clave):
    """Una fila por cargo con las mismas columnas de la tabla mensual."""
    grupos, cuerpo = {}, []
    for v in vacantes:
        grupos.setdefault(v["cargo_base"], []).append(v)
    for c, vs in grupos.items():
        *_, valores = mensual(calculos.indicadores(vs, anio, desde, hasta), clave)["filas"]
        if valores[1] or valores[2]:
            cuerpo.append([c, *valores[1:]])
    b = mensual(calculos.indicadores([], anio, desde, hasta), clave)
    return tabla(f"{b['titulo']} por cargo", [["Cargo", ""], *b["cab"][1:]],
                 sorted(cuerpo, key=lambda f: (-(f[1] + f[2]), f[0])))


def bloques_embudo(d):
    e = d["e"]
    nota = f"Candidatos con entrevista, perfilamiento o requisición en este periodo: {d['periodo']}."
    if d["sin_fecha"]:
        nota += f" Hay {d['sin_fecha']} candidatos sin ninguna fecha, que no se cuentan aquí."
    return [barras("De contactados a seleccionados", nota, e["pasos"]),
            barras("Por qué rechazan la oferta", "Candidatos que rechazan.", e["rechazo"], 10),
            barras("Motivos de concepto desfavorable", "Candidatos entrevistados.", e["desfavorable"], 10)]


def ejecutivo(d):
    """También dibuja los informes gerenciales creados antes de que hubiera varios tipos."""
    i = d["i"]
    return [cifras(["Vacantes gestionadas", i["anual"]["total"]], *([t, pct(i["anual"][k])] for k, t in INDICADORES)),
            *(mensual(i, k) for k, _ in INDICADORES),
            barras("Vacantes tardías por cargo", f"Cubiertas en más de {calculos.META_DIAS} días hábiles.", i["tardias"]),
            barras("Motivos de retiro", "Retiros del periodo por categoría.", i["motivos"]), *bloques_embudo(d)]


def comparativo(vacantes, anio, desde, hasta):
    antes, ahora = (calculos.indicadores(vacantes, a, desde, hasta) for a in (int(anio) - 1, int(anio)))
    a, b = antes["anual"], ahora["anual"]

    def cambio(x, y, unidad=""):
        if x is None or y is None:
            return "—"
        return ("+" if y > x else "") + num(y - x) + unidad
    cab = [["Mes", ""], [str(int(anio) - 1), "pct"], [str(anio), "pct"]]
    return [cifras(*([t, pct(b[k])] for k, t in INDICADORES)),
            tabla("Comparación del periodo", [["Medida", ""], [str(int(anio) - 1), "n"], [str(anio), "n"], ["Cambio", "n"]],
                  [[t, pct(a[k]), pct(b[k]), cambio(a[k], b[k], " puntos")] for k, t in INDICADORES]
                  + [[t, a[k], b[k], cambio(a[k], b[k])] for k, t in (("total", "Vacantes solicitadas"),
                     ("cubiertas", "Vacantes cubiertas"), ("ingresos", "Ingresos"), ("tempranas", "Retiros tempranos"))]),
            *(tabla(f"{t} por mes", cab, [[x["mes"], x[k], y[k]] for x, y in zip(
                [*antes["meses"], a], [*ahora["meses"], b])], total=True) for k, t in INDICADORES)]


def vigentes(vacantes):
    v = sorted((x for x in vacantes if x["estado"] == "Vigente"), key=lambda x: -(x["dias"] or 0))
    dias = [x["dias"] for x in v if x["dias"] is not None]
    cargos = {}
    for x in v:
        cargos[x["cargo_base"]] = cargos.get(x["cargo_base"], 0) + 1
    return [cifras(["Vacantes vigentes", len(v)],
                   [f"Con más de {calculos.META_DIAS} días hábiles", sum(d > calculos.META_DIAS for d in dias)],
                   ["Promedio de días hábiles", num(sum(dias) / len(dias)) if dias else "—"]),
            barras("Vacantes vigentes por cargo", "Cantidad de vacantes abiertas.", sorted(cargos.items(), key=lambda c: (-c[1], c[0]))),
            tabla("Detalle de vacantes vigentes", [["Cargo", ""], ["Motivo", ""], ["Apertura", "fecha"], ["Días hábiles", "n"]],
                  [[x["cargo"], x["motivo"], x["fecha_apertura"], x["dias"]] for x in v])]


def compromisos(cargo=""):
    estados = ("Vencido", "Por vencer", "Pendiente")
    personas = {p["id"]: p for p in filas("SELECT id, nombre, cargo, servicio FROM personal")
                if not cargo or calculos.cargo_base(p["cargo"]) == cargo}
    total, servicios, tipos, vencidos = dict.fromkeys(estados, 0), {}, {}, []
    for pid, docs in expedientes(solo_alertas=True).items():
        docs = [x for x in docs if x["situacion"] in estados]
        if pid not in personas or not docs:
            continue
        p = personas[pid]
        s = servicios.setdefault(p["servicio"] or "Sin servicio", [0, 0, 0, 0])
        s[0] += 1
        for x in docs:
            total[x["situacion"]] += 1
            s[1 + estados.index(x["situacion"])] += 1
            if x["situacion"] == "Vencido":
                tipos[legible(x["nombre"])] = tipos.get(legible(x["nombre"]), 0) + 1
                vencidos.append([p["nombre"], legible(x["nombre"]), x["fecha"] if x["tipo_fecha"] == "vence" else ""])
    vencidos.sort(key=lambda x: x[2] or "9999")
    nota = f"Los {MAX_DETALLE} más antiguos de {len(vencidos)}." if len(vencidos) > MAX_DETALLE else ""
    return [cifras(["Compromisos vencidos", total["Vencido"]], ["Por vencer", total["Por vencer"]],
                   ["Compromisos pendientes", total["Pendiente"]]),
            tabla("Compromisos por servicio", [["Servicio", ""], ["Personas", "n"], ["Vencidos", "n"], ["Por vencer", "n"], ["Pendientes", "n"]],
                  [[k, *v] for k, v in sorted(servicios.items(), key=lambda x: (-x[1][1], -x[1][3], x[0]))]),
            barras("Compromisos vencidos por tipo", "Cantidad de compromisos vencidos.", sorted(tipos.items(), key=lambda c: (-c[1], c[0]))),
            tabla("Compromisos vencidos", [["Persona", ""], ["Compromiso", ""], ["Vencimiento", "fecha"]], vencidos[:MAX_DETALLE], nota)]


def operativo(d):
    i = d.get("i")   # los informes anteriores no traían indicadores
    indicadores = [cifras(*([f"{t}, {d['anio']}", pct(i["anual"][k])] for k, t in INDICADORES)), *(mensual(i, k) for k, _ in INDICADORES)] if i else []
    return [*indicadores, cifras(["Vacantes vigentes", len(d["vigentes"])], [f"Con más de {calculos.META_DIAS} días hábiles", d["tarde"]],
                   *([f"{p}, {d['mes']}", n] for p, n in d["pasos"])),
            tabla("Vacantes vigentes", [["Cargo", ""], ["Apertura", "fecha"], ["Días hábiles", "n"]], d["vigentes"]),
            tabla("Compromisos vencidos y por vencer", [["Persona", ""], ["Compromiso", ""], ["Vence", "fecha"], ["Situación", ""]],
                  [[p, legible(t), f, s] for f, p, t, s in d["documentos"]])]


def periodo(anio, desde, hasta):
    a, b = calculos.MESES[desde - 1].lower(), calculos.MESES[hasta - 1].lower()
    return str(anio) if (desde, hasta) == (1, 12) else f"{a} de {anio}" if desde == hasta else f"{a} a {b} de {anio}"


def base_gerencial(anio, desde=1, hasta=12, cargo=""):
    cands = [dict(c) for c in filas("SELECT * FROM candidatos") if not cargo or calculos.cargo_base(c["cargo"]) == cargo]
    meses = {f"{anio}-{m:02}" for m in range(desde, hasta + 1)}
    return {"periodo": periodo(anio, desde, hasta),
            "i": calculos.indicadores([v for v in todas_vacantes() if not cargo or v["cargo_base"] == cargo], anio, desde, hasta),
            "e": calculos.embudo([c for c in cands if calculos.mes_candidato(c) in meses]),
            "sin_fecha": sum(not calculos.mes_candidato(c) for c in cands)}


def gerencial(clase, anio, desde=1, hasta=12, cargo=""):
    """Datos que se guardan con el informe: quedan fijos aunque después cambien los registros."""
    d = base_gerencial(anio, desde, hasta, cargo)
    i = d["i"]
    vac = [v for v in todas_vacantes() if not cargo or v["cargo_base"] == cargo]
    if clase == "ejecutivo":
        bloques = ejecutivo(d)
    elif clase in ("oportunidad", "cumplimiento", "rotacion"):
        k = {"oportunidad": ("a_tiempo", "tarde"), "cumplimiento": ("total", "cubiertas", "vigentes"),
             "rotacion": ("ingresos", "tempranas")}[clase]
        nombres = {"a_tiempo": "Cubiertas a tiempo", "tarde": "Tardías", "total": "Solicitadas", "cubiertas": "Cubiertas",
                   "vigentes": "Vigentes", "ingresos": "Ingresos", "tempranas": "Retiros tempranos"}
        bloques = [cifras([dict(INDICADORES)[clase], pct(i["anual"][clase])], *([nombres[x], i["anual"][x]] for x in k)),
                   mensual(i, clase), por_cargo(vac, anio, desde, hasta, clase)]
        if clase == "oportunidad":
            bloques.append(barras("Vacantes tardías por cargo", f"Cubiertas en más de {calculos.META_DIAS} días hábiles.", i["tardias"]))
        if clase == "rotacion":
            bloques.append(barras("Motivos de retiro", "Retiros del periodo por categoría.", i["motivos"]))
    elif clase == "candidatos":
        e = d["e"]
        bloques = [cifras(*e["pasos"]), *bloques_embudo(d),
                   tabla("Resultados por cargo", [["Cargo", ""], *([p, "n"] for p, _ in e["pasos"])], [[c, *f] for c, f in e["cargos"]])]
    elif clase == "comparativo":
        bloques = comparativo(vac, anio, desde, hasta)
    elif clase == "vacantes":
        bloques = vigentes(vac)
    else:
        bloques = compromisos(cargo)
    lapso = d["periodo"] if TIPOS[clase][2] else f"al {dt.date.today():%d/%m/%Y}"
    return {"clase": clase, "periodo": lapso, "cargo": cargo, "anio": str(anio), "desde": desde, "hasta": hasta, "bloques": bloques}


def bloques_de(tipo, d):
    return d.get("bloques") or (ejecutivo(d) if tipo == "gerencial" else operativo(d))
