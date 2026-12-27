"""Lectura de los Excel, revisión y guardado de los cambios."""
import datetime as dt
import json
from pathlib import Path

from flask import abort, current_app, flash, g, redirect, render_template, request, send_file, url_for

import lectura
from .archivos import guardar_archivo, nombre_limpio
from .base import Rutas, ahora, anotar, bd, carpeta, filas, puede, requiere, una
from .consultas import expedientes
from .plazos import sincronizar

rutas = Rutas()


def comparar(leido):
    """Qué haría la importación: (nuevos, cambiados, choques, ausentes)."""
    tabla, cerrados = leido["tipo"], {}   # cerrados: compromisos con el plazo cumplido, que no cambian
    hay = {r["clave"]: dict(r) for r in filas(f"SELECT * FROM {tabla}")}
    if tabla == "personal":
        por_id = {r["id"]: r for r in hay.values()}
        for pid, docs in expedientes().items():
            for d in docs:
                if d["tramo"] == "Plazo cumplido":
                    cerrados.setdefault(pid, set()).add(d["nombre"])
                for k in ("estado", "fecha", "nota"):
                    por_id[pid][f"doc:{d['nombre']}:{k}"] = d[k]
    nuevos, cambiados, choques = [], [], []
    for r in leido["registros"]:
        a = hay.pop(r["clave"], None)
        if a is None:
            nuevos.append(r)
            continue
        origen = json.loads(a["origen"])
        for k in r["campos"]:
            if k.startswith("doc:") and k.split(":")[1] in cerrados.get(a["id"], ()):
                r["campos"][k] = origen.get(k, "")   # así el cambio vuelve a ofrecerse después de una prórroga
        cambios, ch = lectura.fusionar(a, origen, r["campos"])
        cambiados.append((a, r, cambios))
        if ch:
            choques.append((a, ch))
    ausentes = [a for a in hay.values() if not a["clave"].startswith("app:")]
    return nuevos, cambiados, choques, ausentes


def siguiente_revision(ids):
    if not ids:
        return redirect(url_for("importar"))
    return redirect(url_for("revisar", iid=ids[0], siguen=",".join(map(str, ids[1:])) or None))


def permiso_para(tipo):
    return "vacantes" if tipo == "vacantes" else "gestionar"


@rutas.route("/importar", methods=["GET", "POST"])
@requiere("importar")
def importar():
    if request.method == "POST":
        subidos = [f for f in request.files.getlist("archivo") if f.filename]
        if not subidos:
            flash("Elige al menos un archivo de Excel.", "error")
        # Los Excel que nadie terminó de importar no se conservan más de un día.
        ayer = (dt.datetime.now() - dt.timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        for viejo in filas("SELECT * FROM importaciones WHERE estado = 'pendiente' AND fecha < ?", ayer):
            for sufijo in ("", ".json"):
                (carpeta() / "archivos" / (viejo["archivo"] + sufijo)).unlink(missing_ok=True)
            bd().execute("DELETE FROM importaciones WHERE id = ?", (viejo["id"],))
        bd().commit()
        ids = []
        for f in subidos:
            try:
                nombre = guardar_archivo(f, {".xlsx", ".xlsm"})
                ruta = carpeta() / "archivos" / nombre
                try:
                    leido = lectura.leer(ruta)
                    if not puede(permiso_para(leido["tipo"])):
                        raise ValueError("Tu usuario no puede importar ese contenido. Las vacantes las importa el Coordinador; "
                                         "las entrevistas y el control documental, las analistas o el Gerente.")
                except Exception as e:
                    ruta.unlink()
                    if type(e) is ValueError:
                        raise
                    current_app.logger.warning("Excel ilegible: %r", e)
                    raise ValueError("No se pudo leer el archivo. Comprueba que abra en Excel y no tenga contraseña.")
            except ValueError as e:
                flash(f"{nombre_limpio(f)}: {e}", "error")
                continue
            # Lo leído se guarda para no procesar el Excel de nuevo en cada paso.
            Path(f"{ruta}.json").write_text(json.dumps(leido, ensure_ascii=False), encoding="utf-8")
            ids.append(bd().execute(
                "INSERT INTO importaciones (nombre, tipo, archivo, fecha, usuario_id) VALUES (?,?,?,?,?)",
                (nombre_limpio(f), leido["tipo"], nombre, ahora(), g.usuario["id"])).lastrowid)
            bd().commit()
        return siguiente_revision(ids)
    return render_template("importar.html", tipos=[t for k, t in lectura.TIPOS.items() if puede(permiso_para(k))], historial=filas(
        "SELECT i.*, u.nombre AS quien FROM importaciones i JOIN usuarios u ON u.id = i.usuario_id"
        " WHERE i.estado = 'aplicada' ORDER BY i.id DESC LIMIT 50"))


@rutas.route("/importar/<int:iid>", methods=["GET", "POST"])
@requiere("importar")
def revisar(iid):
    i = una("SELECT * FROM importaciones WHERE id = ? AND estado = 'pendiente'", iid)
    if i["usuario_id"] != g.usuario["id"]:
        abort(403)
    siguen = [int(x) for x in request.args.get("siguen", "").split(",") if x.isdigit()]
    previo = carpeta() / "archivos" / (i["archivo"] + ".json")
    leido = json.loads(previo.read_text(encoding="utf-8")) if previo.exists() \
        else lectura.leer(carpeta() / "archivos" / i["archivo"])
    tabla = leido["tipo"]
    if not puede(permiso_para(tabla)):
        abort(403)
    con = bd()
    if request.method == "POST":
        con.execute("BEGIN IMMEDIATE")  # nadie edita entre la comparación y el guardado
    nuevos, cambiados, choques, ausentes = comparar(leido)
    con_cambios = [(a, r, c) for a, r, c in cambiados if c]
    if request.method == "GET":
        return render_template("revisar.html", i=i, nuevos=nuevos, cambiados=con_cambios, choques=choques,
                               ausentes=ausentes, avisos=leido["avisos"], siguen=siguen, total=len(leido["registros"]))
    for n, (nombre, tipo) in enumerate(leido["requisitos"]):
        con.execute("INSERT INTO requisitos (nombre, orden, fecha) VALUES (?,?,?)"
                    " ON CONFLICT (nombre) DO UPDATE SET orden = excluded.orden, fecha = excluded.fecha",
                    (nombre, n, tipo))
    req = {r["nombre"]: r["id"] for r in filas("SELECT * FROM requisitos")}

    def guardar_expediente(pid, campos):
        for nombre in {k.split(":")[1] for k in campos if k.startswith("doc:")}:
            con.execute("INSERT OR IGNORE INTO expediente (personal_id, requisito_id) VALUES (?,?)", (pid, req[nombre]))
            for k in ("estado", "fecha", "nota"):
                v = campos.get(f"doc:{nombre}:{k}")
                if v is not None:
                    con.execute(f"UPDATE expediente SET {k} = ? WHERE personal_id = ? AND requisito_id = ?",
                                (v, pid, req[nombre]))
    for r in nuevos:
        d = {k: v for k, v in r["campos"].items() if not k.startswith("doc:")}
        rid = con.execute(f"INSERT INTO {tabla} (clave, fuente, origen, {', '.join(d)}) VALUES (?, ?, ?"
                          + ", ?" * len(d) + ")", (r["clave"], r["fuente"], json.dumps(r["campos"], ensure_ascii=False),
                                                   *d.values())).lastrowid
        if tabla == "personal":
            guardar_expediente(rid, r["campos"])
    for a, r, c in cambiados:
        d = {k: v for k, v in c.items() if not k.startswith("doc:")}
        con.execute(f"UPDATE {tabla} SET fuente = ?, origen = ?" + "".join(f", {k} = ?" for k in d)
                    + (", version = version + 1" if c else "") + " WHERE id = ?",
                    (r["fuente"], json.dumps(r["campos"], ensure_ascii=False), *d.values(), a["id"]))
        if c:
            guardar_expediente(a["id"], c)
            anotar("Actualizado desde Excel", "; ".join(
                f"{k.removeprefix('doc:').replace(':', ' ').replace('_', ' ')}: {a.get(k) or 'vacío'} → {v or 'vacío'}"
                for k, v in c.items()), tabla, a["id"])
    if tabla == "personal":
        sincronizar()
    resumen = f"{len(nuevos)} nuevos, {len(con_cambios)} actualizados, {len(leido['avisos'])} avisos"
    con.execute("UPDATE importaciones SET estado='aplicada', resumen=?, avisos=?, fecha=? WHERE id=?",
                (resumen, json.dumps(leido["avisos"], ensure_ascii=False), ahora(), iid))
    anotar("Importación de Excel", f"{i['nombre']}: {resumen}")
    con.commit()
    previo.unlink(missing_ok=True)
    flash(f"{lectura.TIPOS[tabla]}: {resumen}.", "ok")
    return siguiente_revision(siguen) if siguen else redirect(url_for(tabla))


@rutas.get("/importacion/<int:iid>")
@requiere("importar")
def avisos(iid):
    i = una("SELECT * FROM importaciones WHERE id = ? AND estado = 'aplicada'", iid)
    return render_template("avisos.html", i=i, avisos=json.loads(i["avisos"]))


@rutas.get("/importacion/<int:iid>/original")
@requiere("importar")
def original(iid):
    i = una("SELECT * FROM importaciones WHERE id = ? AND estado = 'aplicada'", iid)
    anotar("Excel original descargado", i["nombre"])
    bd().commit()
    return send_file(carpeta() / "archivos" / i["archivo"], as_attachment=True, download_name=i["nombre"])
