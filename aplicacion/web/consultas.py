"""Inicio, buscador y listas de vacantes, candidatos y personal."""
import datetime as dt

from flask import g, redirect, render_template, request, session, url_for

import calculos
from .base import DIAS, MOTIVOS, POR_PAGINA, Rutas, arg, filas, puede, una

rutas = Rutas()


TABLAS = {"vacantes": "vacante", "candidatos": "candidato", "personal": "persona"}


def anio_elegido(valores):
    """El año pedido, o el más reciente que tenga datos y no sea futuro."""
    hoy = dt.date.today().year
    anios = sorted({v for v in valores if v}, reverse=True)
    pedido = request.args.get("anio", "")
    if pedido not in anios:
        pedido = next((a for a in anios if int(a) <= hoy), str(hoy))
    return pedido, anios or [str(hoy)]


def paginar(lista):
    pag = max(1, request.args.get("p", 1, type=int))
    return lista[(pag - 1) * POR_PAGINA:pag * POR_PAGINA], {
        "pag": pag, "n": len(lista), "desde": min(len(lista), (pag - 1) * POR_PAGINA + 1),
        "hasta": min(len(lista), pag * POR_PAGINA), "mas": len(lista) > pag * POR_PAGINA,
        "args": {k: v for k, v in request.args.items() if k != "p"}}


def coincide(q, *campos):
    t = " " + calculos.normalizar(" ".join(campos))
    return all(x in t for x in calculos.normalizar(q).split())


def todas_vacantes():
    return [calculos.vacante(v) for v in filas("SELECT * FROM vacantes ORDER BY fecha_apertura DESC, id DESC")]


TRAMOS = ["Plazo cumplido", "Vence hoy", "De 1 a 8 días", "De 9 a 15 días"]


def tramo(faltan):
    """Alerta que corresponde a los días que le quedan a un compromiso."""
    return "" if faltan is None or faltan > 15 else TRAMOS[0 if faltan < 0 else 1 if not faltan else 2 if faltan <= 8 else 3]


def expedientes(pid=None, solo_alertas=False):
    """{personal_id: [requisito con su situación]}. solo_alertas omite lo que está al día o no aplica."""
    hoy = dt.date.today()
    donde, p = (" WHERE e.personal_id = ?", (pid,)) if pid else ("", ())
    if solo_alertas:
        limite = dt.date.today() + dt.timedelta(calculos.POR_VENCER_DIAS)
        donde = (" WHERE e.estado IN ('Pendiente','Vencido','Revisar')"
                 " OR (e.estado = 'OK' AND r.fecha = 'vence' AND e.fecha <> '' AND e.fecha <= ?)")
        p = (limite.isoformat(),)
    res = {}
    for e in filas("SELECT e.*, r.nombre, r.fecha AS tipo_fecha, COALESCE(z.limite, '') AS limite FROM expediente e"
                   " JOIN requisitos r ON r.id = e.requisito_id LEFT JOIN plazos z ON z.personal_id = e.personal_id"
                   " AND z.requisito_id = e.requisito_id AND z.cerrado = ''" + donde + " ORDER BY r.orden", *p):
        s = calculos.situacion(e["estado"], e["fecha"] if e["tipo_fecha"] == "vence" else "")
        faltan = (dt.date.fromisoformat(e["limite"]) - hoy).days if e["limite"] else None
        res.setdefault(e["personal_id"], []).append({**dict(e), "situacion": s, "faltan": faltan, "tramo": tramo(faltan)})
    return res


TAREAS_CAND = ["Entrevista hoy", "Falta asistencia", "Falta resultado"]


def cumple_paso(c, paso):
    hoy = dt.date.today().isoformat()
    if paso == "Entrevista hoy":
        return c["fecha_entrevista"] == hoy
    if paso == "Falta asistencia":
        return c["perfilamiento"] == "Acepta" and not c["asistencia"] and not c["seleccion"] and "" < c["fecha_entrevista"] < hoy
    if paso == "Falta resultado":
        return c["asistencia"] == "Asiste" and not c["seleccion"]
    if paso == "Sin gestionar":
        return not (c["perfilamiento"] or c["asistencia"] or c["seleccion"])
    return paso in (c["perfilamiento"], c["asistencia"], c["seleccion"])


def motivos():
    return {k: sorted({*v, *(f[0] for f in filas(f"SELECT DISTINCT {k} FROM candidatos WHERE {k} <> ''"))})
            for k, v in MOTIVOS.items()}


@rutas.get("/buscar")
def buscar():
    q = arg("q")
    if not calculos.normalizar(q):
        return redirect(url_for("inicio"))
    c = [x for x in filas("SELECT * FROM candidatos ORDER BY fecha_entrevista DESC")
         if coincide(q, x["nombre"], x["documento"], x["celular"], x["correo"])]
    p = [x for x in filas("SELECT * FROM personal ORDER BY nombre") if coincide(q, x["nombre"], x["documento"], x["celular"], x["correo"])]
    v = [x for x in todas_vacantes() if coincide(q, x["cargo"], x["contratado"], x["reemplaza"])]
    if len(c) + len(p) + len(v) == 1:
        e, x = ("candidato", c[0]) if c else ("persona", p[0]) if p else ("vacante", v[0])
        return redirect(url_for(e, rid=x["id"]))
    return render_template("buscar.html", q=q, c=c, p=p, v=v)


@rutas.get("/")
def inicio():
    vac = todas_vacantes()
    abiertas = sorted((v for v in vac if v["estado"] == "Vigente"), key=lambda v: -(v["dias"] or 0))
    cuenta = {"Vencido": set(), "Por vencer": set(), "Pendiente": set()}
    plazos = dict.fromkeys(TRAMOS, 0)
    proximos, gerente = [], g.usuario["rol"] == "director"   # su inicio muestra solo resultados
    nombres = {p["id"]: p["nombre"] for p in filas("SELECT id, nombre FROM personal")}
    for pid, docs in expedientes(solo_alertas=True).items():
        for d in docs:
            if d["tramo"]:
                plazos[d["tramo"]] += 1
            if d["situacion"] in cuenta:
                cuenta[d["situacion"]].add(pid)
            if d["fecha"] and (d["situacion"] == "Vencido" or d["situacion"] == "Por vencer" and not gerente):
                proximos.append({**d, "persona": nombres[pid]})
    proximos.sort(key=lambda d: d["fecha"])
    hoy = dt.date.today()
    return render_template("inicio.html", gerente=gerente, recien=session.pop("recien", False), fecha=f"{DIAS[hoy.weekday()]} {hoy.day} de {calculos.MESES[hoy.month - 1].lower()} de {hoy.year}",
                           anio=hoy.year, anual=calculos.indicadores(vac, hoy.year)["anual"] if puede("informe_gerencial") else None,
                           plazos=plazos,
                           vigentes=abiertas, meta=calculos.META_DIAS,
                           tarde=sum((v["dias"] or 0) > calculos.META_DIAS for v in abiertas),
                           cuenta={k: len(x) for k, x in cuenta.items()}, proximos=proximos,
                           vacio=not vac and not nombres and not una("SELECT COUNT(*) AS n FROM candidatos")["n"])


def filtrar_vacantes():
    todas = todas_vacantes()
    q, estado, cargo, anio = arg("q"), arg("estado"), arg("cargo"), arg("anio")
    r = [v for v in todas if (not q or coincide(q, v["cargo"], v["reemplaza"], v["contratado"]))
         and (not cargo or v["cargo_base"] == cargo) and (not anio or v["fecha_apertura"][:4] == anio)
         and (not estado or v["estado"] == estado or (estado == "Tardía" and v["oportuna"] is False)
              or (estado == "Rotación temprana" and v["temprana"]))]
    return r, sorted({v["cargo_base"] for v in todas}), sorted({v["fecha_apertura"][:4] for v in todas} - {""}, reverse=True)


@rutas.get("/vacantes")
def vacantes():
    r, cargos, anios = filtrar_vacantes()
    lista, pg = paginar(r)
    return render_template("vacantes.html", lista=lista, pg=pg, cargos=cargos, anios=anios)


def filtrar_candidatos():
    q, cargo, paso, anio = arg("q"), arg("cargo"), arg("paso"), arg("anio")
    todos = [dict(c) for c in filas("SELECT * FROM candidatos ORDER BY fecha_entrevista DESC, id")]
    r = [c for c in todos if (not q or coincide(q, c["nombre"], c["documento"], c["correo"], c["celular"]))
         and (not cargo or c["cargo"] == cargo) and (not anio or calculos.anio_candidato(c) == anio)
         and (not paso or cumple_paso(c, paso))]
    return r, sorted({c["cargo"] for c in todos}), sorted({calculos.anio_candidato(c) for c in todos} - {""}, reverse=True)


@rutas.get("/candidatos")
def candidatos():
    r, cargos, anios = filtrar_candidatos()
    lista, pg = paginar(r)
    return render_template("candidatos.html", lista=lista, pg=pg, cargos=cargos, anios=anios, motivos=motivos())


def filtrar_personal():
    quien, nombres = arg("responsable"), {u["id"]: u["nombre"] for u in filas("SELECT id, nombre FROM usuarios WHERE rol = 'analista' AND activo = 1")}
    q, servicio, sit, req, plazo = arg("q"), arg("servicio"), arg("situacion"), arg("requisito"), arg("plazo")
    exp, r = expedientes(solo_alertas=True), []
    todos = [dict(p) for p in filas("SELECT * FROM personal ORDER BY nombre")]
    for p in todos:
        docs = [d for d in exp.get(p["id"], []) if (not req or d["nombre"] == req) and (not plazo or d["tramo"] == plazo)]
        p["compromisos"] = [d for d in docs if d["limite"] and (not sit or d["situacion"] == sit)]
        p["limite"] = min((d["limite"] for d in p["compromisos"] if d["faltan"] >= 0), default="")
        p["bloqueados"] = sum(d["faltan"] < 0 for d in p["compromisos"])
        p["cuenta"] = {s: [d["nombre"] for d in docs if d["situacion"] == s]
                       for s in ("Vencido", "Por vencer", "Pendiente", "Revisar")}
        if ((not q or coincide(q, p["nombre"], p["documento"], p["cargo"]))
                and (not servicio or p["servicio"] == servicio)
                and (not quien or (nombres.get(p["analista_id"]) or "Sin asignar") == quien)
                and (not sit or any(d["situacion"] == sit for d in docs)) and (not plazo or p["compromisos"])):
            r.append(p)
    return r, sorted({p["servicio"] for p in todos} - {""})


def compromisos_filtrados():
    return [d for p in filtrar_personal()[0] for d in p["compromisos"]]


@rutas.get("/personal")
def personal():
    r, servicios = filtrar_personal()
    lista, pg = paginar(r)
    proximo = min(((d["limite"], p["nombre"], p["id"], d["nombre"]) for p in r for d in p["compromisos"] if d["faltan"] >= 0), default=None)
    segundos = 0
    equipo = filas("SELECT id, nombre FROM usuarios WHERE rol = 'analista' AND activo = 1 ORDER BY id")
    manana = (dt.date.today() + dt.timedelta(1)).isoformat()
    if proximo:
        fin = dt.datetime.combine(dt.date.fromisoformat(proximo[0]) + dt.timedelta(1), dt.time())
        segundos = int((fin - dt.datetime.now()).total_seconds())
    return render_template("personal.html", analistas=equipo, responsables=["Sin asignar", *(a["nombre"] for a in equipo)], manana=manana, proximo=proximo, segundos=segundos, cantidad=sum(len(p["compromisos"]) for p in r), TRAMOS=TRAMOS, lista=lista, pg=pg, servicios=servicios,
                           requisitos=filas("SELECT nombre FROM requisitos ORDER BY orden"))
