"""Cómo se muestran números, fechas y nombres en las pantallas."""



def num(x):
    return "—" if x is None else f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def dia(t):
    return f"{t[8:10]}/{t[5:7]}/{t[:4]}" if t else "—"


SIGLAS = {"bls": "BLS", "acls": "ACLS", "uci": "UCI", "poct": "POCT", "eps": "EPS", "arl": "ARL", "afp": "AFP",
          "buk": "BUK", "rethus": "RETHUS", "sarlaft": "SARLAFT", "covid": "COVID", "cedula": "cédula",
          "titulos": "títulos", "policia": "policía", "procuraduria": "procuraduría", "contraloria": "contraloría",
          "medica": "médica", "periodico": "periódico", "atencion": "atención", "victimas": "víctimas",
          "quimicos": "químicos", "sedacion": "sedación", "radioproteccion": "radioprotección", "gestion": "gestión",
          "esterilizacion": "esterilización", "autorizacion": "autorización", "psicotecnica": "psicotécnica",
          "tecnica": "técnica", "poliza": "póliza", "tetano": "tétano", "induccion": "inducción"}


def titulo(t):
    """Nombre legible de un requisito. En la base queda como vino del Excel, que es su identificador."""
    t = " ".join(SIGLAS.get(p, p) for p in t.lower().split())
    return t[:1].upper() + t[1:]
