"""Archivos de los candidatos y documentos del expediente."""
import datetime as dt
import uuid
import zipfile
from pathlib import Path

from flask import abort, flash, g, redirect, render_template, request, send_file, url_for

import lectura
from .base import Rutas, TIPOS_ARCHIVO, ahora, anotar, bd, carpeta, requiere, una
from .consultas import expedientes
from .plazos import bloqueo, sincronizar

rutas = Rutas()


# Cómo empieza el contenido de cada formato admitido.
_ZIP, _OLE = b"PK\x03\x04", b"\xd0\xcf\x11\xe0"
FIRMAS = {".pdf": (b"%PDF",), ".doc": (_OLE, b"{\\rtf"), ".docx": (_ZIP,), ".xls": (_OLE,), ".xlsx": (_ZIP,), ".xlsm": (_ZIP,),
          ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG",)}
EXTENSIONES = set(FIRMAS) - {".xlsm"}
MAX_DESCOMPRIMIDO = 300 * 1024 * 1024


def comprobar_contenido(f, ext):
    """El contenido debe ser del formato que dice el nombre, y no crecer sin medida al abrirse."""
    inicio = f.stream.read(8)
    f.stream.seek(0)
    if not inicio.startswith(FIRMAS[ext]):
        raise ValueError(f"El contenido no es de un archivo {ext}.")
    if _ZIP in FIRMAS[ext]:
        try:
            with zipfile.ZipFile(f.stream) as z:
                grande = sum(x.file_size for x in z.infolist()) > MAX_DESCOMPRIMIDO
        except zipfile.BadZipFile:
            raise ValueError("El archivo está dañado.")
        finally:
            f.stream.seek(0)
        if grande:
            raise ValueError("El archivo es demasiado grande al descomprimirse.")


def guardar_archivo(f, permitidas):
    ext = Path(f.filename or "").suffix.lower()
    if ext not in permitidas:
        raise ValueError("Formato no admitido. Usa: " + ", ".join(sorted(permitidas)))
    comprobar_contenido(f, ext)
    nombre = uuid.uuid4().hex + ext
    f.save(carpeta() / "archivos" / nombre)
    return nombre


def nombre_limpio(f):
    return (f.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:150]


def adjuntar(f, entidad, eid, tipo, tabla):
    archivo = guardar_archivo(f, EXTENSIONES)
    bd().execute("INSERT INTO archivos (entidad, entidad_id, tipo, nombre, archivo, subido, usuario_id)"
                 " VALUES (?,?,?,?,?,?,?)", (entidad, eid, tipo, nombre_limpio(f), archivo, ahora(), g.usuario["id"]))
    anotar("Archivo agregado", f"{tipo}: {nombre_limpio(f)}", tabla, eid)


@rutas.post("/candidato/<int:rid>/archivo")
@requiere("gestionar")
def archivo_candidato(rid):
    una("SELECT id FROM candidatos WHERE id = ?", rid)
    f, tipo = request.files.get("archivo"), request.form.get("tipo")
    try:
        if not f or not f.filename or tipo not in TIPOS_ARCHIVO:
            raise ValueError("Elige el tipo y el archivo.")
        adjuntar(f, "candidato", rid, tipo, "candidatos")
        bd().commit()
        flash("Archivo guardado.", "ok")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("candidato", rid=rid))


@rutas.route("/persona/<int:rid>/requisito/<int:qid>", methods=["GET", "POST"])
@requiere("gestionar")
def requisito(rid, qid):
    p = una("SELECT * FROM personal WHERE id = ?", rid)
    e = next((e for e in expedientes(rid).get(rid, []) if e["requisito_id"] == qid), None) or abort(404)
    if request.method == "POST":
        estado, fecha = request.form.get("estado", ""), request.form.get("fecha", "")
        nota, f = request.form.get("nota", "").strip(), request.files.get("archivo")
        try:
            if bloqueo(rid, qid):
                raise ValueError(bloqueo(rid, qid))
            if estado and estado not in lectura.ESTADOS_DOC:
                raise ValueError("Elige un estado de la lista.")
            if fecha:
                try:
                    dt.date.fromisoformat(fecha)
                except ValueError:
                    raise ValueError("Revisa la fecha.")
            if request.form.get("previo") != f"{e['estado']}|{e['fecha']}|{e['nota']}":
                raise ValueError("Otra persona cambió este requisito mientras lo editabas. Revisa los datos actuales.")
            if f and f.filename:
                adjuntar(f, "personal", rid, e["nombre"], "personal")
            nuevo = {"estado": estado, "fecha": fecha, "nota": nota}
            cambios = [f"{k}: {e[k] or 'vacío'} → {v or 'vacío'}" for k, v in nuevo.items() if v != e[k]]
            if cambios:
                bd().execute("UPDATE expediente SET estado=?, fecha=?, nota=? WHERE personal_id=? AND requisito_id=?",
                             (estado, fecha, nota, rid, qid))
                anotar("Expediente", f"{e['nombre']}: " + "; ".join(cambios), "personal", rid)
                sincronizar(rid)
            bd().commit()
            flash(f"{e['nombre']}: guardado.", "ok")
            return redirect(url_for("persona", rid=rid) + "#expediente")
        except ValueError as err:
            bd().rollback()
            flash(str(err), "error")
    return render_template("requisito.html", p=p, e=e, bloqueado=bloqueo(rid, qid))


@rutas.get("/archivo/<int:aid>")
def archivo(aid):
    a = una("SELECT * FROM archivos WHERE id = ? AND anulado = 0", aid)
    anotar("Archivo descargado", a["nombre"], "candidatos" if a["entidad"] == "candidato" else "personal", a["entidad_id"])
    bd().commit()
    return send_file(carpeta() / "archivos" / a["archivo"], as_attachment=True, download_name=a["nombre"])


@rutas.post("/archivo/<int:aid>/retirar")
@requiere("retirar")
def retirar_archivo(aid):
    a = una("SELECT * FROM archivos WHERE id = ? AND anulado = 0", aid)
    cand = a["entidad"] == "candidato"
    if not cand:   # el soporte de un compromiso con el plazo cumplido tampoco cambia
        q = bd().execute("SELECT id FROM requisitos WHERE nombre = ?", (a["tipo"],)).fetchone()
        if q and bloqueo(a["entidad_id"], q["id"]):
            flash(bloqueo(a["entidad_id"], q["id"]), "error")
            return redirect(url_for("persona", rid=a["entidad_id"]))
    bd().execute("UPDATE archivos SET anulado = 1 WHERE id = ?", (aid,))
    anotar("Archivo retirado", a["nombre"], "candidatos" if cand else "personal", a["entidad_id"])
    bd().commit()
    flash("Archivo retirado.", "ok")
    return redirect(url_for("candidato" if cand else "persona", rid=a["entidad_id"]))
