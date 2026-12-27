"""Indicadores, informes en PDF y descargas en Excel."""
import datetime as dt
import io
import json

import openpyxl
from flask import abort, g, redirect, render_template, request, send_file, url_for
from openpyxl.styles import Font

import calculos
from . import pdf, plantillas
from .base import Rutas, ahora, anotar, arg, bd, filas, puede, requiere, una
from .consultas import (anio_elegido, expedientes, filtrar_candidatos, filtrar_personal, filtrar_vacantes,
    todas_vacantes)

rutas = Rutas()


def periodo_pedido(origen):
    def mes(k, defecto):
        m = origen.get(k, defecto, type=int)
        return m if 1 <= m <= 12 else defecto
    a, b = mes("desde", 1), mes("hasta", 12)
    return min(a, b), max(a, b)


def anios_con_datos():
    return [f[0] for f in filas("SELECT substr(fecha_apertura,1,4) FROM vacantes UNION SELECT substr(fecha_ingreso,1,4)"
                                " FROM vacantes")] + [calculos.anio_candidato(c) for c in filas("SELECT * FROM candidatos")]


@rutas.get("/indicadores")
@requiere("informe_gerencial")
def indicadores():
    anio, anios = anio_elegido(anios_con_datos())
    desde, hasta = periodo_pedido(request.args)
    return render_template("indicadores.html", anio=anio, anios=anios, desde=desde, hasta=hasta,
                           d=plantillas.base_gerencial(anio, desde, hasta))


def datos_operativo():
    vigentes = sorted((v for v in todas_vacantes() if v["estado"] == "Vigente"), key=lambda v: -(v["dias"] or 0))
    hoy = dt.date.today()
    mes = f"{hoy:%Y-%m}"
    e = calculos.embudo([dict(c) for c in filas("SELECT * FROM candidatos") if calculos.mes_candidato(c) == mes])
    nombres = {p["id"]: p["nombre"] for p in filas("SELECT id, nombre FROM personal")}
    docs = sorted(([d["fecha"], nombres[p], d["nombre"], d["situacion"]] for p, ds in expedientes(solo_alertas=True).items()
                   for d in ds if d["situacion"] in ("Vencido", "Por vencer")), key=lambda x: x[0] or "9999")
    return {"periodo": f"al {hoy:%d/%m/%Y}", "anio": hoy.year, "i": calculos.indicadores(todas_vacantes(), hoy.year, 1, hoy.month), "mes": f"{calculos.MESES[hoy.month - 1].lower()} de {hoy.year}",
            "vigentes": [[v["cargo"], v["fecha_apertura"], v["dias"]] for v in vigentes],
            "tarde": sum((v["dias"] or 0) > calculos.META_DIAS for v in vigentes), "pasos": e["pasos"], "documentos": docs}


def crear_informe(tipo, d, autor, comentario=""):
    titulo = (plantillas.TIPOS[d["clase"]][0] if tipo == "gerencial" else "Informe operativo de selección") + ", " + d["periodo"]
    return bd().execute("INSERT INTO informes (tipo, titulo, comentario, datos, creado, autor) VALUES (?,?,?,?,?,?)",
                        (tipo, titulo, comentario, json.dumps(d, ensure_ascii=False), ahora(), autor)).lastrowid


def texto(k):
    return request.form.get(k, "").strip().replace("\r\n", "\n")


@rutas.route("/informes", methods=["GET", "POST"])
def informes():
    cargos = sorted({v["cargo_base"] for v in todas_vacantes()})
    if request.method == "POST":
        tipo = request.form.get("tipo", "")
        if tipo not in ("gerencial", "operativo") or not puede("informe_" + tipo):
            abort(403)
        if tipo == "gerencial":
            anio, clase, cargo = request.form.get("anio", type=int), request.form.get("clase", "ejecutivo"), texto("cargo")
            if not anio or not 2000 <= anio <= 2100 or clase not in plantillas.TIPOS or cargo and cargo not in cargos:
                abort(404)
            d = plantillas.gerencial(clase, anio, *periodo_pedido(request.form), cargo)
            d |= {"dirigido": texto("dirigido"), "recomendaciones": texto("recomendaciones")}
        else:
            d = datos_operativo()
        n = crear_informe(tipo, d, g.usuario["nombre"], texto("comentario"))
        anotar("Informe creado", una("SELECT titulo FROM informes WHERE id = ?", n)["titulo"])
        bd().commit()
        return redirect(url_for("informe", nid=n))
    anio, anios = anio_elegido(anios_con_datos())
    pedido = {"clase": "ejecutivo", "anio": anio, "desde": 1, "hasta": 12}
    pedido |= {k: request.args[k] for k in ("clase", "anio", "cargo") if request.args.get(k)}
    if "desde" in request.args:
        pedido["desde"], pedido["hasta"] = periodo_pedido(request.args)
    base = request.args.get("base", type=int)
    if base and puede("informe_gerencial"):   # repetir un informe con los mismos parámetros
        pedido |= informe_visible(base)[1]
    ver = "" if puede("informe_gerencial") else " WHERE tipo = 'operativo'"
    return render_template("informes.html", pedido=pedido, anios=anios, cargos=cargos, TIPOS=plantillas.TIPOS,
                           lista=filas("SELECT * FROM informes" + ver + " ORDER BY id DESC LIMIT 200"))


def informe_visible(nid):
    n = una("SELECT * FROM informes WHERE id = ?", nid)
    if n["tipo"] == "gerencial" and not puede("informe_gerencial"):
        abort(403)
    return n, json.loads(n["datos"])


@rutas.get("/informe/<int:nid>")
def informe(nid):
    n, d = informe_visible(nid)
    return render_template("informe.html", n=n, d=d, bloques=plantillas.bloques_de(n["tipo"], d))


@rutas.get("/informe/<int:nid>.pdf")
def informe_pdf(nid):
    n, d = informe_visible(nid)
    contenido = pdf.generar(n, d, plantillas.bloques_de(n["tipo"], d))
    anotar("Descarga en PDF", n["titulo"])
    bd().commit()
    return send_file(io.BytesIO(contenido), mimetype="application/pdf", as_attachment=True,
                     download_name=n["titulo"].replace("/", "-") + ".pdf")


@rutas.get("/informe/<int:nid>.xlsx")
def informe_excel(nid):
    n, d = informe_visible(nid)
    if n["tipo"] == "gerencial":   # los gerenciales solo salen en PDF protegido
        abort(404)
    hojas = [("Indicadores", ["Mes", "% oportunidad", "% cumplimiento", "% rotación temprana"],
              [[m[k] for k in ("mes", "oportunidad", "cumplimiento", "rotacion")] for m in [*d["i"]["meses"], d["i"]["anual"]]])] if "i" in d else []
    hojas += [("Vacantes vigentes", ["Cargo", "Apertura", "Días hábiles"], d["vigentes"]),
             ("Embudo del mes", ["Paso", "Candidatos"], d["pasos"]),
             ("Compromisos", ["Vence", "Persona", "Compromiso", "Situación"], d["documentos"])]
    if n["comentario"]:
        hojas.append(("Comentario", ["Comentario"], [[n["comentario"]]]))
    return libro_excel(n["titulo"].replace("/", "-"), hojas)


def libro_excel(nombre, hojas):
    """hojas: [(título, encabezados, filas)]"""
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for titulo, cab, cuerpo in hojas:
        h = libro.create_sheet(titulo)
        for r, fila in enumerate([cab, *cuerpo], 1):
            for c, valor in enumerate(fila, 1):
                if isinstance(valor, str) and len(valor) == 10 and valor[4:5] == valor[7:8] == "-":
                    valor = calculos.fecha(valor)
                celda = h.cell(r, c, valor)
                if isinstance(valor, str):
                    celda.data_type = "s"  # un texto que empiece por "=" no se vuelve fórmula
                elif isinstance(valor, float):
                    celda.number_format = "0.0"
                elif isinstance(valor, dt.date):
                    celda.number_format = "dd/mm/yyyy"
                if r == 1:
                    celda.font = Font(bold=True)
        for c, t in enumerate(cab, 1):
            h.column_dimensions[openpyxl.utils.get_column_letter(c)].width = max(13, min(36, len(t) + 4))
        h.freeze_panes = "A2"
        if cuerpo:
            h.auto_filter.ref = h.dimensions
    salida = io.BytesIO()
    libro.save(salida)
    salida.seek(0)
    anotar("Descarga en Excel", nombre)
    bd().commit()
    return send_file(salida, as_attachment=True, download_name=f"{nombre}.xlsx")


def si_no(x):
    return "" if x is None else "Sí" if x else "No"


@rutas.get("/descargar/<que>.xlsx")
@requiere("listas")
def descargar(que):
    if que == "vacantes":
        return libro_excel("Vacantes", [("Vacantes", ["Cargo", "Requisición", "Motivo", "Reemplaza a", "Apertura",
            "Estado", "Cierre", "Días hábiles", "Oportuna", "Contratado", "Ingreso", "Sigue activo", "Retiro",
            "Días en el cargo", "Rotación temprana", "Motivo de retiro", "Categoría de retiro"],
            [[v["cargo"], v["fecha_requisicion"], v["motivo"], v["reemplaza"], v["fecha_apertura"], v["estado"],
              v["fecha_cierre"], v["dias"], si_no(v["oportuna"]), v["contratado"], v["fecha_ingreso"], v["activo"],
              v["fecha_retiro"], v["dias_cargo"], si_no(v["temprana"]), v["motivo_retiro"], v["categoria_retiro"]]
             for v in filtrar_vacantes()[0]])])
    if que == "candidatos":
        campos = ["cargo", "documento", "nombre", "celular", "correo", "fecha_requisicion", "fecha_perfilamiento",
                  "fecha_entrevista", "perfilamiento", "rechazo", "asistencia", "seleccion", "desfavorable", "observaciones"]
        return libro_excel("Candidatos", [("Candidatos", ["Cargo", "Documento", "Nombre", "Celular", "Correo",
            "Requisición", "Perfilamiento", "Entrevista", "Estado perfilamiento", "Motivo de rechazo", "Asistencia",
            "Selección", "Motivo desfavorable", "Observaciones"],
            [[c[k] for k in campos] for c in filtrar_candidatos()[0]])])
    if que == "personal":
        exp = expedientes(solo_alertas=True)
        cuerpo = [[p["documento"], p["nombre"], p["cargo"], p["servicio"], d["nombre"], d["situacion"],
                   d["fecha"], d["nota"]] for p in filtrar_personal()[0] for d in exp.get(p["id"], [])
                  if d["situacion"] in ("Vencido", "Por vencer", "Pendiente", "Revisar")
                  and (not arg("situacion") or d["situacion"] == arg("situacion"))
                  and (not arg("requisito") or d["nombre"] == arg("requisito"))]
        return libro_excel("Compromisos por gestionar", [("Compromisos", ["Documento", "Nombre", "Cargo", "Servicio",
                            "Requisito", "Situación", "Fecha", "Nota"], cuerpo)])
    abort(404)
