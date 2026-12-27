"""Envío de avisos desde el Outlook institucional, con Microsoft Graph.

Microsoft está retirando el envío con usuario y clave (SMTP básico), así que la aplicación se identifica con un
registro que crea el área de sistemas. Su secreto lo escribe el Superadministrador y queda solo en este servidor."""
import json
import re
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage
from urllib.parse import quote, urlencode

from .base import carpeta

VACIA = {"inquilino": "", "cliente": "", "secreto": "", "activo": False}
ID = r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"


def archivo():
    return carpeta() / "correo.json"


def leer():
    f = archivo()
    return {**VACIA, **(json.loads(f.read_text(encoding="utf-8")) if f.exists() else {})}


def guardar(c):
    f = archivo()
    f.touch(0o600)
    f.write_text(json.dumps(c), encoding="utf-8")


def valido(t):
    return bool(re.fullmatch(r"[^@\s,;:<>\"/?#]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", t or ""))


def del_formulario(f, previo):
    c = {k: f.get(k, "").strip() for k in ("inquilino", "cliente", "secreto")}
    c["activo"] = bool(f.get("activo"))
    if not re.fullmatch(ID, c["inquilino"]) or not re.fullmatch(ID, c["cliente"]):
        raise ValueError("Revisa los dos identificadores. Tienen la forma 00000000-0000-0000-0000-000000000000.")
    if not c["secreto"] and (c["inquilino"], c["cliente"]) == (previo["inquilino"], previo["cliente"]):
        c["secreto"] = previo["secreto"]
    if not c["secreto"]:
        raise ValueError("Escribe el secreto que entregó el área de sistemas.")
    return c


def pedir(url, datos, cabeceras):
    with urllib.request.urlopen(urllib.request.Request(url, datos, cabeceras), timeout=20) as r:
        cuerpo = r.read()
    return json.loads(cuerpo) if cuerpo else {}


def explicar(e):
    """Traduce el rechazo de Microsoft a lo que hay que hacer."""
    texto = e.read().decode("utf-8", "replace")
    if "AADSTS7000222" in texto:
        return "El secreto caducó. Pide uno nuevo al área de sistemas."
    if e.code in (400, 401):
        return "Microsoft no aceptó los identificadores o el secreto."
    if e.code == 403:
        return "La aplicación no tiene permiso para enviar desde ese correo. Pide al área de sistemas que lo autorice."
    if e.code == 404:
        return "Microsoft no encontró el buzón que envía. Revisa el correo de la analista."
    return f"Microsoft respondió con el error {e.code}."


def enviar(mensajes, c):
    """mensajes: [(remitente, destinatarios, asunto, texto, al_enviar)]. Lanza ValueError con la explicación."""
    if not mensajes:
        return
    try:
        llave = pedir(f"https://login.microsoftonline.com/{c['inquilino']}/oauth2/v2.0/token", urlencode({
            "client_id": c["cliente"], "client_secret": c["secreto"], "grant_type": "client_credentials",
            "scope": "https://graph.microsoft.com/.default"}).encode(), {})["access_token"]
        for de, para, asunto, texto, al_enviar in mensajes:
            pedir(f"https://graph.microsoft.com/v1.0/users/{quote(de)}/sendMail", json.dumps({"message": {
                "subject": asunto, "body": {"contentType": "Text", "content": texto},
                "toRecipients": [{"emailAddress": {"address": x}} for x in para]}}).encode(),
                {"Authorization": f"Bearer {llave}", "Content-Type": "application/json"})
            al_enviar()
    except urllib.error.HTTPError as e:
        raise ValueError(explicar(e)) from None
    except (OSError, KeyError, json.JSONDecodeError) as e:
        raise ValueError(f"No hay comunicación con Microsoft: {e}") from e


def probar_google(de, clave, para, asunto, texto):
    """Un solo correo desde una cuenta de Google. La contraseña de aplicación se usa y se olvida. Lanza ValueError."""
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = de, para, asunto
    m.set_content(texto)
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(de, clave)
            s.send_message(m)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("Google no aceptó la contraseña de aplicación. Revisa que sea de esa cuenta y que "
                         "la empresa permita usarlas.") from None
    except smtplib.SMTPRecipientsRefused:
        raise ValueError("Google no aceptó la dirección que recibe. Revísala.") from None
    except smtplib.SMTPException as e:
        raise ValueError(f"Google no envió el correo ({type(e).__name__}).") from None
    except OSError as e:
        raise ValueError(f"No hay comunicación con Google: {e}") from None
