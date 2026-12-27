"""Reglas de cálculo de la plantilla «Informe anual de selección»."""
import datetime as dt
import re
import unicodedata
from functools import lru_cache

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre"]
META_DIAS = 20          # cobertura oportuna, en días hábiles
ROTACION_DIAS = 60      # retiro temprano, en días calendario desde el ingreso
POR_VENCER_DIAS = 60


def normalizar(t):
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", " ", t.upper()).strip()


def cargo_base(cargo):
    """Como la columna «Cargo normalizado»: sin tildes ni el texto desde el paréntesis."""
    return normalizar(cargo.split("(")[0]) or normalizar(cargo)


def fecha(t):
    return dt.date.fromisoformat(t) if t else None


@lru_cache
def festivos(anio):
    """Festivos de Colombia (Ley 51 de 1983; Virgen de Chiquinquirá desde 2026)."""
    a, b, c = anio % 19, anio // 100, anio % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    mes, dia = divmod(h + k - 7 * m + 114, 31)
    pascua = dt.date(anio, mes, dia + 1)
    fijos = [(1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25)]
    al_lunes = [(1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11)]
    if anio >= 2026:
        al_lunes.append((7, 9))
    dias = {dt.date(anio, *f) for f in fijos}
    dias |= {d + dt.timedelta((7 - d.weekday()) % 7) for d in (dt.date(anio, *f) for f in al_lunes)}
    return frozenset(dias | {pascua + dt.timedelta(n) for n in (-3, -2, 43, 64, 71)})


def dias_habiles(desde, hasta):
    """Días hábiles después de «desde» y hasta «hasta», incluido."""
    n, d = 0, desde
    while d < hasta:
        d += dt.timedelta(1)
        n += d.weekday() < 5 and d not in festivos(d.year)
    return n


def vacante(v, hoy=None):
    """Agrega a una vacante sus campos calculados."""
    hoy = hoy or dt.date.today()
    v = dict(v)
    ap, ci, ing, ret = (fecha(v[k]) for k in ("fecha_apertura", "fecha_cierre", "fecha_ingreso", "fecha_retiro"))
    cubierta = v["estado"] == "Cubierta"
    fin = ci if cubierta else hoy
    v["dias"] = dias_habiles(ap, fin) if ap and fin else None
    v["oportuna"] = None if not cubierta or v["dias"] is None else v["dias"] <= META_DIAS
    v["dias_cargo"] = (ret - ing).days if v["activo"] == "No" and ret and ing else None
    v["temprana"] = v["dias_cargo"] is not None and v["dias_cargo"] <= ROTACION_DIAS
    v["cargo_base"] = cargo_base(v["cargo"])
    return v


def _pct(a, b):
    return a / b * 100 if b else None


def indicadores(vacantes, anio, desde=1, hasta=12):
    """vacantes: resultado de vacante(). Oportunidad y cumplimiento van por mes de apertura;
    rotación, por mes de ingreso; motivos, por año de retiro."""
    meses = []
    periodo = {f"{anio}-{m:02}" for m in range(desde, hasta + 1)}
    abiertas = [v for v in vacantes if v["fecha_apertura"][:7] in periodo]
    ingresos = [v for v in vacantes if v["fecha_ingreso"][:7] in periodo]

    def fila(nombre, ab, ing):
        ok, tarde = sum(v["oportuna"] is True for v in ab), sum(v["oportuna"] is False for v in ab)
        cub, temp = sum(v["estado"] == "Cubierta" for v in ab), sum(v["temprana"] for v in ing)
        return {"mes": nombre, "ingresos": len(ing), "tempranas": temp, "rotacion": _pct(temp, len(ing)),
                "a_tiempo": ok, "tarde": tarde, "oportunidad": _pct(ok, ok + tarde),
                "total": len(ab), "cubiertas": cub, "vigentes": len(ab) - cub, "cumplimiento": _pct(cub, len(ab))}
    for p in sorted(periodo):
        meses.append(fila(MESES[int(p[5:]) - 1], [v for v in abiertas if v["fecha_apertura"][:7] == p],
                          [v for v in ingresos if v["fecha_ingreso"][:7] == p]))
    tardias, motivos = {}, {}
    for v in abiertas:
        if v["oportuna"] is False:
            tardias[v["cargo_base"]] = tardias.get(v["cargo_base"], 0) + 1
    retiros = [v for v in vacantes if v["fecha_retiro"][:7] in periodo and v["activo"] == "No"]
    for v in retiros:
        k = v["categoria_retiro"] or "Sin registrar"
        motivos[k] = motivos.get(k, 0) + 1

    def orden(d):
        return sorted(d.items(), key=lambda x: (-x[1], x[0]))
    return {"meses": meses, "anual": fila("Total", abiertas, ingresos),
            "tardias": orden(tardias), "motivos": orden(motivos)}


def mes_candidato(c):
    return (c["fecha_entrevista"] or c["fecha_perfilamiento"] or c["fecha_requisicion"])[:7]


def anio_candidato(c):
    return mes_candidato(c)[:4]


def embudo(cands):
    def cuenta(campo, cs):
        d = {}
        for c in cs:
            if c[campo]:
                d[c[campo]] = d.get(c[campo], 0) + 1
        return sorted(d.items(), key=lambda x: (-x[1], x[0]))
    cargos = {}
    for c in cands:
        f = cargos.setdefault(c["cargo"], [0, 0, 0, 0])
        for i, si in enumerate((True, c["perfilamiento"] == "Acepta", c["asistencia"] == "Asiste",
                                c["seleccion"] == "Seleccionado")):
            f[i] += si
    pasos = [sum(f[i] for f in cargos.values()) for i in range(4)]
    return {"pasos": list(zip(["Contactados", "Aceptan la entrevista", "Asisten", "Seleccionados"], pasos)),
            "cargos": sorted(cargos.items(), key=lambda x: -x[1][0]),
            "rechazo": cuenta("rechazo", [c for c in cands if c["perfilamiento"] == "Rechaza"]),
            "desfavorable": cuenta("desfavorable", cands)}


def situacion(estado, vence, hoy=None):
    """Estado real de un documento. Un «OK» con la fecha de vencimiento pasada está vencido."""
    if estado == "OK" and vence:
        falta = (fecha(vence) - (hoy or dt.date.today())).days
        return "Vencido" if falta < 0 else "Por vencer" if falta <= POR_VENCER_DIAS else "OK"
    return estado or "Sin dato"
