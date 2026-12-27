"""Plazo de los compromisos: un mes calendario, alertas, bloqueo al vencer y prórrogas del Coordinador."""
import calendar
import datetime as dt
import re
from urllib.parse import quote

from flask import flash, g, redirect, render_template, request, url_for

from . import correo
from .acceso import verificar
from .base import PERMISOS, ROLES, Rutas, ahora, anotar, bd, filas, requiere, una
from .consultas import compromisos_filtrados, expedientes, filtrar_personal
from .formato import titulo

rutas = Rutas()
ABIERTAS = ("Vencido", "Pendiente", "Revisar")
HITOS = (0, 8, 15)          # días que faltan para el plazo cuando se avisa
MAX_PRORROGA = 366          # días


def un_mes_despues(d):
    anio, mes = d.year + d.month // 12, d.month % 12 + 1
    return d.replace(year=anio, month=mes, day=min(d.day, calendar.monthrange(anio, mes)[1]))


def sincronizar(pid=None):
    """Abre el plazo de los compromisos nuevos y cierra el de los que ya se cumplieron."""
    hoy = dt.date.today()
    exp = expedientes(pid) if pid else expedientes(solo_alertas=True)
    abiertos = {(p, d["requisito_id"]) for p, ds in exp.items() for d in ds if d["situacion"] in ABIERTAS}
    hay = {(r["personal_id"], r["requisito_id"]): r for r in filas(
        "SELECT * FROM plazos" + (" WHERE personal_id = ?" if pid else ""), *([pid] if pid else []))}
    for k in abiertos:
        r = hay.get(k)
        if r and not r["cerrado"]:
            continue
        # Marcarlo cumplido y devolverlo a pendiente no regala un mes nuevo.
        if r and r["cerrado"] >= (hoy - dt.timedelta(31)).isoformat():
            bd().execute("UPDATE plazos SET cerrado = '' WHERE personal_id = ? AND requisito_id = ?", k)
        else:
            bd().execute("INSERT OR REPLACE INTO plazos (personal_id, requisito_id, creado, limite) VALUES (?,?,?,?)",
                         (*k, hoy.isoformat(), un_mes_despues(hoy).isoformat()))
    bd().executemany("UPDATE plazos SET cerrado = ? WHERE personal_id = ? AND requisito_id = ?",
                     [(hoy.isoformat(), *k) for k, r in hay.items() if not r["cerrado"] and k not in abiertos])


def registrar_avisos():
    hoy, n = dt.date.today(), 0
    for r in filas("SELECT * FROM plazos WHERE cerrado = '' AND limite <= ?", (hoy + dt.timedelta(max(HITOS))).isoformat()):
        faltan = (dt.date.fromisoformat(r["limite"]) - hoy).days
        hito = next(h for h in HITOS if faltan <= h)
        n += bd().execute("INSERT OR IGNORE INTO avisos (personal_id, requisito_id, limite, hito, fecha) VALUES (?,?,?,?,?)",
                          (r["personal_id"], r["requisito_id"], r["limite"], hito, hoy.isoformat())).rowcount
    return n


def renglon(a):
    faltan = (dt.date.fromisoformat(a["limite"]) - dt.date.today()).days
    cuando = "plazo cumplido" if faltan < 0 else "vence hoy" if not faltan else f"faltan {faltan} días"
    return f"{titulo(a['requisito'])}: {cuando}, {a['limite'][8:]}/{a['limite'][5:7]}/{a['limite'][:4]}"


def por_enviar():
    """Avisos de los últimos tres días que siguen abiertos y todavía no salieron por correo."""
    return filas("""SELECT a.*, p.nombre, p.analista_id, r.nombre AS requisito FROM avisos a
        JOIN personal p ON p.id = a.personal_id JOIN requisitos r ON r.id = a.requisito_id
        JOIN plazos z ON z.personal_id = a.personal_id AND z.requisito_id = a.requisito_id AND z.limite = a.limite AND z.cerrado = ''
        WHERE a.correo = '' AND a.fecha >= ? ORDER BY a.limite, p.nombre""",
                 (dt.date.today() - dt.timedelta(3)).isoformat())


def analistas():
    return filas("SELECT id, nombre, correo FROM usuarios WHERE rol = 'analista' AND activo = 1 ORDER BY id")


def redactar():
    """Un correo por analista responsable, desde su buzón, para ella y el Coordinador.
    Lo que no tiene responsable les llega a todas las analistas. Devuelve los mensajes y lo que falta."""
    equipo = {a["id"]: a for a in analistas()}
    jefe = [u["correo"] for u in filas("SELECT correo FROM usuarios WHERE rol = 'jefe' AND activo = 1 AND correo <> ''")]
    con_correo = [a for a in equipo.values() if a["correo"]]
    grupos, mensajes, falta = {}, [], []
    for a in por_enviar():
        grupos.setdefault(a["analista_id"] if a["analista_id"] in equipo else None, []).append(a)
    for quien, lista in grupos.items():
        remitentes = [equipo[quien]] if quien else con_correo
        if not remitentes or not remitentes[0]["correo"]:
            falta.append("Falta el correo de " + (equipo[quien]["nombre"] if quien else "las analistas") + ".")
            continue
        lineas = [f"- {a['nombre']}. {renglon(a)}" for a in lista[:50]]
        if len(lista) > 50:
            lineas.append(f"Y {len(lista) - 50} más. La lista completa está en Compromisos, dentro de la aplicación.")

        def al_enviar(lista=lista):
            bd().executemany("UPDATE avisos SET correo = ? WHERE personal_id = ? AND requisito_id = ? AND limite = ? AND hito = ?",
                             [(ahora(), a["personal_id"], a["requisito_id"], a["limite"], a["hito"]) for a in lista])
            bd().commit()

        mensajes.append((remitentes[0]["correo"], list(dict.fromkeys([r["correo"] for r in remitentes] + jefe)),
                         f"Compromisos por vencer: {len(lista)}",
                         "Estos compromisos están por cumplir su plazo o lo cumplen hoy:\n\n" + "\n".join(lineas)
                         + ("" if quien else "\n\nEstas personas no tienen analista responsable. Asígnala en Compromisos.")
                         + f"\n\nCuando pasa el plazo quedan bloqueados, y solo el {ROLES['jefe']} puede prorrogarlos.",
                         al_enviar))
    return mensajes, falta


def revisar():
    """La rutina diaria: actualiza plazos, registra las alertas del día y las envía por correo."""
    sincronizar()
    n = registrar_avisos()
    bd().commit()
    c = correo.leer()
    if not c["activo"]:
        return f"{n} avisos nuevos. El correo no está activado."
    mensajes, falta = redactar()
    correo.enviar(mensajes, c)
    if falta:
        raise ValueError(" ".join(falta))
    return f"{n} avisos nuevos, {len(mensajes)} correos enviados."


def bloqueo(pid, qid):
    """Mensaje si el compromiso ya no se puede modificar."""
    r = bd().execute("SELECT limite FROM plazos WHERE personal_id = ? AND requisito_id = ? AND cerrado = '' AND limite < ?",
                     (pid, qid, dt.date.today().isoformat())).fetchone()
    return "El plazo de este compromiso ya se cumplió. Pide una prórroga al Coordinador de Recursos Humanos." if r else ""


def whatsapp(persona, docs):
    """Enlace que abre WhatsApp con el mensaje escrito. Lo envía una persona: no se automatiza."""
    m = re.search(r"(?<!\d)(?:\+?57[\s.-]*)?(3(?:[\s.-]?\d){9})(?!\d)", persona["celular"])
    pendientes = [d for d in docs if d["limite"]]
    if not m or not pendientes:
        return ""
    t = f"Hola, {persona['nombre']}. Te escribimos de Talento Humano. Tienes compromisos por entregar:\n" + "\n".join(
        "- " + renglon({"requisito": d["nombre"], "limite": d["limite"]}) for d in pendientes[:8])
    if len(pendientes) > 8:
        t += f"\nY {len(pendientes) - 8} más."
    return "https://wa.me/57" + re.sub(r"\D", "", m[1]) + "?text=" + quote(t)


def autorizar(items):
    """Prorroga los compromisos dados con el usuario y la clave del Coordinador. Lanza ValueError."""
    hoy, limite = dt.date.today(), request.form.get("limite", "")
    try:
        nuevo = dt.date.fromisoformat(limite)
    except ValueError:
        raise ValueError("Indica la nueva fecha del plazo.")
    if not hoy < nuevo <= hoy + dt.timedelta(MAX_PRORROGA):
        raise ValueError("La nueva fecha debe ser posterior a hoy y no pasar de un año.")
    motivo = request.form.get("motivo", "").strip()[:300]
    if not motivo:
        raise ValueError("Escribe el motivo de la prórroga.")
    items = [i for i in items if i["limite"] and i["limite"] < limite]
    if not items:
        raise ValueError("Elige al menos un compromiso con un plazo anterior a la nueva fecha.")
    u = verificar(request.form.get("autoriza", "").strip(), request.form.get("clave", ""))
    if not u or u["rol"] not in PERMISOS["prorrogar"] or u["cambiar_clave"]:
        raise ValueError("No se autorizó. Hace falta el usuario y la clave del Coordinador de Recursos Humanos, "
                         "que ya debe haber cambiado su clave temporal.")
    for i in items:
        bd().execute("UPDATE plazos SET limite = ? WHERE personal_id = ? AND requisito_id = ? AND cerrado = ''",
                     (limite, i["personal_id"], i["requisito_id"]))
        anotar("Prórroga autorizada", f"{i['nombre']}: {i['limite']} → {limite}. Motivo: {motivo}. Solicitó: {g.usuario['nombre']}",
               "personal", i["personal_id"], usuario=u["nombre"])
    bd().commit()
    return len(items)


@rutas.post("/persona/<int:rid>/prorroga")
@requiere("solicitar")
def prorrogar(rid):
    una("SELECT id FROM personal WHERE id = ?", rid)
    elegidos = set(request.form.getlist("requisito", type=int))
    try:
        n = autorizar([d for d in expedientes(rid).get(rid, []) if d["requisito_id"] in elegidos])
        flash(f"Prórroga autorizada para {n} {'compromiso' if n == 1 else 'compromisos'}.", "ok")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("persona", rid=rid) + "#expediente")


@rutas.post("/personal/prorroga")
@requiere("solicitar")
def prorrogar_lista():
    """Prórroga para todos los compromisos de la lista filtrada."""
    items = compromisos_filtrados()
    try:
        if request.form.get("cantidad") != str(len(items)):
            raise ValueError("La lista cambió mientras la revisabas. Comprueba la cantidad y repite la solicitud.")
        flash(f"Prórroga autorizada para {autorizar(items)} compromisos.", "ok")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("personal", **request.args))


def asignar(personas):
    aid = request.form.get("analista", type=int)
    quien = next((a["nombre"] for a in analistas() if a["id"] == aid), "")
    if not quien:
        flash("Elige una analista.", "error")
        return
    bd().executemany("UPDATE personal SET analista_id = ? WHERE id = ?", [(aid, p) for p in personas])
    for p in personas:
        anotar("Analista responsable", quien, "personal", p)
    bd().commit()
    flash(f"{quien} queda como responsable de {len(personas)} {'persona' if len(personas) == 1 else 'personas'}.", "ok")


@rutas.post("/persona/<int:rid>/responsable")
@requiere("solicitar")
def responsable(rid):
    una("SELECT id FROM personal WHERE id = ?", rid)
    asignar([rid])
    return redirect(url_for("persona", rid=rid))


@rutas.post("/personal/responsable")
@requiere("solicitar")
def responsable_lista():
    """La misma analista para todas las personas de la lista filtrada."""
    personas = [p["id"] for p in filtrar_personal()[0]]
    if request.form.get("cantidad") == str(len(personas)):
        asignar(personas)
    else:
        flash("La lista cambió mientras la revisabas. Comprueba la cantidad y repite.", "error")
    return redirect(url_for("personal", **request.args))


def nombre_corto(nombre):
    """Primer nombre e iniciales: la prueba puede ir a un correo de fuera."""
    primero, *resto = titulo(nombre).split() or ["Sin nombre"]
    return " ".join([primero, *(p[0].upper() + "." for p in resto)])


def redactar_prueba(maximo=20):
    """El resumen de los compromisos con 15 días o más. No registra avisos ni marca ninguno como enviado."""
    r = filas("""SELECT p.id, p.nombre, r.nombre AS requisito, z.limite FROM plazos z JOIN personal p ON p.id = z.personal_id
        JOIN requisitos r ON r.id = z.requisito_id WHERE z.cerrado = '' AND z.limite >= ? ORDER BY z.limite, p.nombre, r.orden""",
              (dt.date.today() + dt.timedelta(15)).isoformat())
    if not r:
        raise ValueError("No hay compromisos con 15 días o más de plazo para la prueba.")
    lineas = [f"- {nombre_corto(a['nombre'])} {renglon(a)}" for a in r[:maximo]]
    if len(r) > maximo:
        lineas.append(f"Y {len(r) - maximo} más.")
    return len(r), (f"Este es un correo de prueba de la aplicación de Talento Humano.\n\nHay {len(r)} compromisos con 15 días o más "
                    f"de plazo, de {len({a['id'] for a in r})} personas:\n\n" + "\n".join(lineas)
                    + "\n\nLos nombres van abreviados. Esta prueba no cuenta como aviso.")


@rutas.post("/administracion/avisos/prueba")
@requiere("seguridad")
def probar_correo():
    """Prueba con una cuenta de Google: sale a una sola dirección, la que se escribe, y a nadie más."""
    f = request.form
    de = next((a for a in analistas() if a["id"] == f.get("de", type=int)), None)
    para, clave = f.get("para", "").strip(), "".join(f.get("clave_google", "").split())
    try:
        if not de or not correo.valido(de["correo"]):
            raise ValueError("Elige una cuenta con correo para enviar.")
        if not correo.valido(para):
            raise ValueError("Escribe una sola dirección válida para recibir la prueba.")
        if not clave.isascii() or not clave:
            raise ValueError("Escribe la contraseña de aplicación de Google.")
        n, texto = redactar_prueba()
        correo.probar_google(de["correo"], clave, para, f"[Prueba] Compromisos por vencer: {n}", texto)
        anotar("Correo de prueba enviado", f"De {de['correo']} a {para}, con {n} compromisos")
        bd().commit()
        flash(f"Google aceptó el correo de prueba para {para}. Revisa también la carpeta de spam.", "ok")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("avisos_correo"))


@rutas.route("/administracion/avisos", methods=["GET", "POST"])
@requiere("seguridad")
def avisos_correo():
    c, equipo = correo.leer(), analistas()
    if request.method == "POST":
        try:
            c = correo.del_formulario(request.form, c)
            correo.guardar(c)
            anotar("Avisos por correo configurados", "Activados" if c["activo"] else "Desactivados")
            bd().commit()
            flash("Configuración guardada.", "ok")
            if request.form.get("probar"):
                if not all(a["correo"] for a in equipo):
                    raise ValueError("Falta el correo de una analista. Escríbelo en Usuarios y repite la prueba.")
                correo.enviar([(a["correo"], [a["correo"]], "Prueba de avisos de Talento Humano",
                                "Si lees este mensaje, los avisos de compromisos pueden salir desde este correo.", lambda: None)
                               for a in equipo], c)
                flash("Correo de prueba enviado a " + ", ".join(a["correo"] for a in equipo) + ".", "ok")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(url_for("avisos_correo"))
    return render_template("avisos_correo.html", c=c, equipo=equipo,
                           coordinador=filas("SELECT nombre, correo FROM usuarios WHERE rol = 'jefe' AND activo = 1"), ultimos=filas(
        "SELECT fecha, hito, COUNT(*) AS n, SUM(correo <> '') AS enviados"
        " FROM avisos GROUP BY fecha, hito ORDER BY fecha DESC, hito LIMIT 30"))
