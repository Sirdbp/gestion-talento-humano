"""Crear y editar vacantes, candidatos y personal."""
import datetime as dt
import uuid

from flask import abort, flash, g, jsonify, redirect, render_template, request, url_for

import calculos
import lectura
from .base import Rutas, anotar, bd, filas, puede, requiere, una
from .consultas import TABLAS, expedientes, motivos
from .plazos import analistas, bloqueo, sincronizar, whatsapp

rutas = Rutas()


CAMPOS = {
    "vacantes": ["cargo", "fecha_requisicion", "motivo", "reemplaza", "fecha_apertura", "estado", "fecha_cierre",
                 "contratado", "fecha_ingreso", "activo", "fecha_retiro", "motivo_retiro", "categoria_retiro"],
    "candidatos": ["cargo", "documento", "nombre", "celular", "correo", "convocatoria", "condiciones",
                   "fecha_requisicion", "fecha_perfilamiento", "fecha_entrevista", "perfilamiento", "rechazo",
                   "asistencia", "seleccion", "desfavorable", "discapacidad", "observaciones"],
    "personal": ["documento", "nombre", "cargo", "fecha_ingreso", "celular", "correo", "servicio", "subservicio",
                 "contrato", "tipo", "observaciones"]}
OPCIONES = {"motivo": lectura.MOTIVOS_VACANTE, "estado": lectura.ESTADOS_VACANTE, "activo": ["Sí", "No"],
            "categoria_retiro": lectura.CATEGORIAS_RETIRO, "perfilamiento": lectura.PERFILAMIENTO,
            "asistencia": lectura.ASISTENCIA, "seleccion": lectura.SELECCION}


def del_formulario(tabla, base=None):
    """Valida los campos comunes. Lanza ValueError con el mensaje para la persona.
    Con base, los campos que no vienen en el formulario conservan su valor."""
    base = base or {}
    d = {k: request.form.get(k, base.get(k, "")).strip().replace("\r\n", "\n") for k in CAMPOS[tabla]}
    for k, v in d.items():
        if k.startswith("fecha") and v:
            try:
                dt.date.fromisoformat(v)
            except ValueError:
                raise ValueError("Revisa las fechas.")
        if v and k in OPCIONES and v not in OPCIONES[k]:
            raise ValueError("Revisa las opciones elegidas.")
    if not d["cargo"]:
        raise ValueError("Indica el cargo.")
    if tabla != "vacantes" and not d["nombre"]:
        raise ValueError("Indica el nombre.")
    if tabla == "personal" and not d["documento"]:
        raise ValueError("Indica el documento de identidad.")
    if d.get("asistencia") == "No asiste":   # sin asistencia no hay selección
        d["seleccion"] = d["desfavorable"] = ""
    if tabla == "vacantes":
        if not d["fecha_apertura"]:
            raise ValueError("Indica la fecha de apertura.")
        d["estado"] = d["estado"] or "Vigente"
        if d["estado"] == "Cubierta" and not d["fecha_cierre"]:
            raise ValueError("Una vacante cubierta necesita fecha de cierre.")
        if d["estado"] == "Vigente" and d["fecha_cierre"]:
            raise ValueError("Una vacante vigente no lleva fecha de cierre. Cámbiala a «Cubierta» o borra la fecha.")
        if d["fecha_cierre"] and d["fecha_cierre"] < d["fecha_apertura"]:
            raise ValueError("La fecha de cierre es anterior a la de apertura.")
        if d["fecha_retiro"] and d["fecha_ingreso"] and d["fecha_retiro"] < d["fecha_ingreso"]:
            raise ValueError("La fecha de retiro es anterior a la de ingreso.")
        if d["fecha_retiro"] and d["activo"] != "No":
            raise ValueError("Si hay fecha de retiro, «¿Sigue activo?» debe ser «No».")
    return d


def actualizar(tabla, fila, d):
    """Guarda los campos que cambiaron. Devuelve False si otra persona guardó antes."""
    cambios = {k: v for k, v in d.items() if v != fila[k]}
    if request.form.get("version") != str(fila["version"]):
        return False
    r = bd().execute(f"UPDATE {tabla} SET " + "".join(f"{k} = ?, " for k in cambios)
                     + "version = version + 1 WHERE id = ? AND version = ?",
                     (*cambios.values(), fila["id"], fila["version"]))
    if not r.rowcount:
        return False
    if cambios:
        anotar("Edición", "; ".join(f"{k.replace('_', ' ')}: {fila[k] or 'vacío'} → {v or 'vacío'}"
                                    for k, v in cambios.items()), tabla, fila["id"])
    return True


def requisitos_iniciales(pid, cargo):
    """Lo que no aplica a la mayoría de quienes tienen el mismo cargo empieza como «No aplica»."""
    pares = [p["id"] for p in filas("SELECT id, cargo FROM personal WHERE id <> ?", pid)
             if calculos.cargo_base(p["cargo"]) == calculos.cargo_base(cargo)]
    marcas = ",".join("?" * len(pares))
    no_aplica = {r["requisito_id"] for r in filas(
        "SELECT requisito_id FROM expediente WHERE personal_id IN (" + marcas + ") GROUP BY requisito_id"
        " HAVING SUM(estado = 'No aplica') * 2 > COUNT(*)", *pares)} if pares else set()
    bd().executemany("INSERT INTO expediente (personal_id, requisito_id, estado) VALUES (?,?,?)",
                     [(pid, q["id"], "No aplica" if q["id"] in no_aplica else "Pendiente")
                      for q in filas("SELECT id FROM requisitos")])


def ficha_de(tabla, rid):
    """Muestra o guarda una ficha. rid 0 es un registro nuevo."""
    permiso = "vacantes" if tabla == "vacantes" else "gestionar"
    fila = dict(una(f"SELECT * FROM {tabla} WHERE id = ?", rid)) if rid else \
        {**{k: "" for k in CAMPOS[tabla]}, "id": 0, "version": 0, "fuente": ""}
    if not rid and not puede(permiso):
        abort(403)
    if not rid and request.method == "GET":
        if tabla == "candidatos" and request.args.get("como"):  # otro candidato de la misma convocatoria
            otro = una("SELECT * FROM candidatos WHERE id = ?", request.args.get("como", type=int))
            fila.update({k: otro[k] for k in ("cargo", "convocatoria", "condiciones", "fecha_requisicion",
                                              "fecha_perfilamiento", "fecha_entrevista")})
        if tabla == "personal" and request.args.get("candidato"):
            otro = una("SELECT * FROM candidatos WHERE id = ?", request.args.get("candidato", type=int))
            fila.update({k: otro[k] for k in ("documento", "nombre", "cargo", "celular", "correo")})
    if request.method == "POST":
        if not puede(permiso):
            abort(403)
        try:
            d = del_formulario(tabla)
            if rid:
                if not actualizar(tabla, fila, d):
                    bd().rollback()
                    flash("Otra persona modificó este registro mientras lo editabas. Revisa los datos "
                          "actuales y repite tu cambio.", "error")
                    return redirect(request.path)
            else:
                rid = bd().execute(f"INSERT INTO {tabla} (clave, fuente, {', '.join(d)}) VALUES (?, ?"
                                   + ", ?" * len(d) + ")", ("app:" + uuid.uuid4().hex, "Creado en la aplicación",
                                                            *d.values())).lastrowid
                if tabla == "personal":
                    requisitos_iniciales(rid, d["cargo"])
                    if g.usuario["rol"] == "analista":
                        bd().execute("UPDATE personal SET analista_id = ? WHERE id = ?", (g.usuario["id"], rid))
                    sincronizar(rid)
                anotar("Creación", d.get("nombre") or d["cargo"], tabla, rid)
            bd().commit()
            flash("Cambios guardados.", "ok")
            if request.form.get("otro") and tabla == "candidatos":
                return redirect(url_for("candidato", rid=0, como=rid))
            return redirect(url_for(TABLAS[tabla], rid=rid))
        except ValueError as e:
            flash(str(e), "error")
            fila.update({k: request.form.get(k, "") for k in CAMPOS[tabla]})
    ent = TABLAS[tabla] if tabla == "candidatos" else tabla
    extra = {"historial": filas("SELECT * FROM auditoria WHERE entidad = ? AND entidad_id = ? ORDER BY id DESC LIMIT 50",
                                tabla, rid),
             "archivos": filas("SELECT a.*, u.nombre AS quien FROM archivos a JOIN usuarios u ON u.id = a.usuario_id"
                               " WHERE entidad = ? AND entidad_id = ? AND anulado = 0 ORDER BY a.id DESC", ent, rid)}
    if tabla == "vacantes" and rid:
        try:
            extra["calc"] = calculos.vacante(fila)
        except ValueError:  # fechas aún sin corregir en el formulario
            extra["calc"] = None
    if tabla != "vacantes":
        doc = fila["documento"]
        extra["postulaciones"] = filas("SELECT * FROM candidatos WHERE documento = ? AND documento <> '' AND"
                                       " id <> ? ORDER BY fecha_entrevista", doc, rid if tabla == "candidatos" else 0)
        extra["contratado"] = filas("SELECT id, nombre, cargo FROM personal WHERE documento = ? AND documento <> ''"
                                    " AND id <> ?", doc, rid if tabla == "personal" else 0)
    if tabla == "personal":
        extra["expediente"] = expedientes(rid).get(rid, []) if rid else []
        extra["analistas"] = analistas()
        extra["whatsapp"] = whatsapp(fila, extra["expediente"])
        extra["manana"] = (dt.date.today() + dt.timedelta(1)).isoformat()
    if tabla == "candidatos":
        extra["motivos"] = motivos()
    if tabla == "vacantes":
        extra["hoy"] = dt.date.today().isoformat()
        extra["elegidos"] = [c["nombre"] for c in filas(
            "SELECT DISTINCT nombre FROM candidatos WHERE seleccion = 'Seleccionado' ORDER BY fecha_entrevista DESC LIMIT 100")]
    extra["cargos"] = [c["cargo"] for c in filas(f"SELECT DISTINCT cargo FROM {tabla} ORDER BY cargo")]
    return render_template(TABLAS[tabla] + ".html", x=fila, ed=puede(permiso), **extra)


@rutas.route("/vacante/<int:rid>", methods=["GET", "POST"])
def vacante(rid):
    return ficha_de("vacantes", rid)


@rutas.post("/vacante/<int:rid>/<paso>")
@requiere("vacantes")
def paso_vacante(rid, paso):
    """Atajos: cubrir la vacante o registrar el retiro sin recorrer todo el formulario."""
    fila = dict(una("SELECT * FROM vacantes WHERE id = ?", rid))
    if paso == "cubrir":
        if not request.form.get("contratado", "").strip():
            flash("Indica a quién se contrató.", "error")
            return redirect(url_for("vacante", rid=rid))
        fijo = {"estado": "Cubierta", "activo": "Sí",
                "fecha_ingreso": request.form.get("fecha_ingreso") or request.form.get("fecha_cierre", "")}
    elif paso == "retiro":
        if not request.form.get("fecha_retiro"):
            flash("Indica la fecha de retiro.", "error")
            return redirect(url_for("vacante", rid=rid))
        fijo = {"activo": "No"}
    else:
        abort(404)
    try:
        d = del_formulario("vacantes", {**fila, **fijo})
        d.update(fijo)
        if not actualizar("vacantes", fila, d):
            raise ValueError("Otra persona modificó esta vacante. Revisa los datos actuales y repite el cambio.")
        bd().commit()
        flash("Vacante cubierta." if paso == "cubrir" else "Retiro registrado.", "ok")
    except ValueError as e:
        bd().rollback()
        flash(str(e), "error")
    return redirect(url_for("vacante", rid=rid))


# Cambios de un solo dato desde las listas. «previo» es el valor que la persona estaba viendo.
def fallo(mensaje, codigo=409):
    bd().rollback()
    return jsonify(error=mensaje), codigo


@rutas.post("/candidato/<int:rid>/rapido")
@requiere("gestionar")
def rapido_candidato(rid):
    campo, valor, previo = (request.form.get(k, "").strip() for k in ("campo", "valor", "previo"))
    una("SELECT id FROM candidatos WHERE id = ?", rid)
    if campo not in ("perfilamiento", "asistencia", "seleccion", "rechazo", "desfavorable") or len(valor) > 80 \
            or (valor and campo in OPCIONES and valor not in OPCIONES[campo]):
        return fallo("Ese valor no es válido.", 400)
    bd().execute("BEGIN IMMEDIATE")
    c = una("SELECT * FROM candidatos WHERE id = ?", rid)
    if c[campo] != previo:
        return fallo(f"Otra persona ya lo cambió a «{c[campo] or 'sin dato'}». Actualiza la página.")
    if campo in ("seleccion", "desfavorable") and valor and c["asistencia"] == "No asiste":
        return fallo("No asistió a la entrevista, así que la selección no continúa.")
    d = {campo: valor}
    if campo == "asistencia" and valor == "No asiste":
        d["seleccion"] = d["desfavorable"] = ""
    if campo == "perfilamiento" and valor != "Rechaza":
        d["rechazo"] = ""
    if campo == "seleccion":
        if valor != "Desfavorable":
            d["desfavorable"] = ""
        if valor and not c["asistencia"]:
            d["asistencia"] = "Asiste"  # tener resultado implica que asistió
    d = {k: v for k, v in d.items() if v != c[k]}
    if d:
        bd().execute("UPDATE candidatos SET " + "".join(f"{k} = ?, " for k in d) + "version = version + 1 WHERE id = ?",
                     (*d.values(), rid))
        anotar("Edición", "; ".join(f"{k}: {c[k] or 'vacío'} → {v or 'vacío'}" for k, v in d.items()), "candidatos", rid)
    bd().commit()
    return jsonify(valores=d)


@rutas.post("/persona/<int:rid>/requisito/<int:qid>/rapido")
@requiere("gestionar")
def rapido_requisito(rid, qid):
    campo, valor, previo = (request.form.get(k, "") for k in ("campo", "valor", "previo"))
    try:
        if campo == "fecha" and valor:
            dt.date.fromisoformat(valor)
        elif campo not in ("estado", "fecha") or (campo == "estado" and valor and valor not in lectura.ESTADOS_DOC):
            raise ValueError
    except ValueError:
        return fallo("Ese valor no es válido.", 400)
    bd().execute("BEGIN IMMEDIATE")
    e = next((e for e in expedientes(rid).get(rid, []) if e["requisito_id"] == qid), None) or abort(404)
    if bloqueo(rid, qid):
        return fallo(bloqueo(rid, qid))
    if e[campo] != previo:
        return fallo("Otra persona ya lo cambió. Actualiza la página.")
    if valor != previo:
        bd().execute(f"UPDATE expediente SET {campo} = ? WHERE personal_id = ? AND requisito_id = ?", (valor, rid, qid))
        anotar("Expediente", f"{e['nombre']}: {campo}: {previo or 'vacío'} → {valor or 'vacío'}", "personal", rid)
        sincronizar(rid)
    bd().commit()
    e = next(e for e in expedientes(rid)[rid] if e["requisito_id"] == qid)
    return jsonify(valores={campo: valor}, situacion=render_template("_sello.html", s=e["situacion"]),
                   plazo=render_template("_plazo.html", e=e))


@rutas.route("/candidato/<int:rid>", methods=["GET", "POST"])
def candidato(rid):
    return ficha_de("candidatos", rid)


@rutas.route("/persona/<int:rid>", methods=["GET", "POST"])
def persona(rid):
    return ficha_de("personal", rid)


