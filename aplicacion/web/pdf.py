"""Informes en PDF. Se abren e imprimen sin clave; copiar, editar o extraer texto pide la clave de protección."""
import secrets

from fpdf import FPDF, FontFace
from fpdf.enums import AccessPermission, EncryptionMethod

from .base import carpeta
from .formato import dia, num

MARINO, MARCA, BARRA, SUAVE, LINEA, FONDO = (10, 37, 80), (0, 84, 166), (42, 120, 214), (80, 97, 118), (219, 228, 238), (241, 245, 250)
CAMBIOS = str.maketrans({"—": "-", "–": "-", "“": '"', "”": '"', "‘": "'", "’": "'", "…": "...", "•": "-", "≤": "<=", "≥": ">=", "\t": " "})
ANCHO = 185.8   # carta, con márgenes de 15 mm


def archivo_clave():
    return carpeta() / "clave-pdf"


def clave_de_proteccion():
    """La que fijó el Superadministrador. Sin ella se usa una al azar: el PDF queda protegido y nadie puede quitarle la protección."""
    f = archivo_clave()
    return f.read_text(encoding="utf-8") if f.exists() else secrets.token_urlsafe(24)


def guardar_clave(clave):
    f = archivo_clave()
    f.write_text(clave, encoding="utf-8")
    f.chmod(0o600)


def limpio(t):
    """Las letras incluidas en todo lector de PDF solo cubren el alfabeto latino."""
    return str(t).translate(CAMBIOS).encode("latin-1", "replace").decode("latin-1")


def valor(v, clase):
    return dia(v) if clase == "fecha" else "-" if v is None or v == "" else f"{num(v)} %" if clase == "pct" else v


class Documento(FPDF):
    def __init__(self, titulo):
        super().__init__(format="letter")
        self.nombre = limpio(titulo)
        self.set_margins(15, 15)
        self.set_auto_page_break(True, 20)
        self.set_title(self.nombre)
        self.set_lang("es")
        self.alias_nb_pages()

    def header(self):
        if self.page_no() > 1:
            self.letra(8, SUAVE)
            self.cell(0, 5, self.nombre, new_x="LMARGIN", new_y="NEXT")
            self.ln(3)

    def footer(self):
        self.set_y(-14)
        self.letra(8, SUAVE)
        self.cell(ANCHO / 2, 5, "Talento Humano. Documento solo para impresión.")
        self.cell(ANCHO / 2, 5, f"Página {self.page_no()} de {{nb}}", align="R")

    def letra(self, tam, color=(19, 35, 58), negrita=False):
        self.set_font("helvetica", "B" if negrita else "", tam)
        self.set_text_color(*color)

    def parrafo(self, t, tam=10, color=(19, 35, 58), alto=5):
        self.letra(tam, color)
        self.multi_cell(0, alto, limpio(t), align="L", new_x="LMARGIN", new_y="NEXT")

    def titulo(self, t, nota="", junto=22):
        if self.will_page_break(junto):
            self.add_page()
        self.ln(5)
        self.letra(13, MARINO, True)
        self.multi_cell(0, 6, limpio(t), align="L", new_x="LMARGIN", new_y="NEXT")
        if nota:
            self.parrafo(nota, 9, SUAVE, 4.5)
        self.ln(1.5)

    def portada(self, d, autor, creado):
        self.set_fill_color(*MARINO)
        self.rect(0, 0, self.w, 34, "F")
        self.set_xy(15, 9)
        self.letra(9, (255, 255, 255))
        self.cell(0, 5, "TALENTO HUMANO", new_x="LMARGIN", new_y="NEXT")
        self.letra(17, (255, 255, 255), True)
        self.multi_cell(0, 7.5, self.nombre, align="L")
        self.set_xy(15, 39)
        for t, v in (("Dirigido a", d.get("dirigido")), ("Cargo", d.get("cargo")), ("Elaborado por", autor), ("Fecha", dia(creado[:10]))):
            if v:
                self.letra(9.5, SUAVE)
                self.cell(27, 5.5, t)
                self.letra(9.5)
                self.multi_cell(0, 5.5, limpio(v), align="L", new_x="LMARGIN", new_y="NEXT")

    def cifras(self, b):
        self.ln(4)
        por_fila = min(4, len(b["datos"]))
        ancho = (ANCHO - 4 * (por_fila - 1)) / por_fila
        for k in range(0, len(b["datos"]), por_fila):
            if self.will_page_break(24):
                self.add_page()
            y = self.get_y()
            for c, (t, v) in enumerate(b["datos"][k:k + por_fila]):
                x = 15 + c * (ancho + 4)
                self.set_fill_color(*FONDO)
                self.set_draw_color(*LINEA)
                self.rect(x, y, ancho, 20, "DF")
                self.set_xy(x + 2, y + 2.5)
                self.letra(8.5, SUAVE)
                self.multi_cell(ancho - 4, 3.8, limpio(t), align="L")
                self.set_xy(x + 2, y + 11)
                self.letra(15, MARINO, True)
                self.cell(ancho - 4, 7, limpio(v))
            self.set_xy(15, y + 24)

    def tabla(self, b):
        alto = 30 + 6.4 * len(b["filas"])
        self.titulo(b["titulo"], b["nota"], alto if alto < 130 else 40)   # una tabla corta no se parte entre dos páginas
        if not b["filas"]:
            return self.parrafo("Sin datos para este informe.")
        clases = [c for _, c in b["cab"]]
        # la primera columna y las de texto se reparten lo que dejan los números
        anchos = [{"n": 24, "pct": 36, "fecha": 26}.get(c, 0) for c in clases]
        texto = [2 if k == 0 else 1.3 for k, c in enumerate(clases) if not c]
        libre, reparto = ANCHO - sum(anchos), iter(texto)
        anchos = [a or libre * next(reparto) / sum(texto) for a in anchos]
        self.letra(9)
        self.set_draw_color(*LINEA)
        self.set_fill_color(255, 255, 255)
        with self.table(col_widths=anchos, width=ANCHO, line_height=5, padding=(0.7, 1.5), borders_layout="HORIZONTAL_LINES",
                        text_align=["RIGHT" if c in ("n", "pct") else "LEFT" for c in clases],
                        headings_style=FontFace(emphasis="BOLD", color=MARINO, fill_color=FONDO)) as t:
            t.row([limpio(c) for c, _ in b["cab"]])
            for k, f in enumerate(b["filas"]):
                negrita = FontFace(emphasis="BOLD") if b["total"] and k == len(b["filas"]) - 1 else None
                t.row([limpio(valor(v, c)) for v, c in zip(f, clases)], style=negrita)

    def barras(self, b):
        self.titulo(b["titulo"], b["nota"], 24 + min(6 * len(b["datos"]), 90))
        if not b["datos"]:
            return self.parrafo("Sin datos para este informe.")
        tope = max(n for _, n in b["datos"]) or 1
        for t, n in b["datos"]:
            if self.will_page_break(6):
                self.add_page()
            y = self.get_y()
            self.letra(9)
            t = limpio(t)
            while self.get_string_width(t) > 60:
                t = t[:-4].rstrip() + "..."
            self.cell(63, 6, t)
            self.set_fill_color(*BARRA)
            largo = 105 * n / tope
            if n:
                self.rect(78, y + 1.2, max(largo, 0.6), 3.6, "F")
            self.set_xy(79 + largo, y)
            self.cell(15, 6, str(n))
            self.set_xy(15, y + 6)


def generar(n, d, bloques):
    doc = Documento(n["titulo"])
    # ponytail: AES-256 lo abren los lectores de 2008 en adelante
    doc.set_encryption(owner_password=clave_de_proteccion(), encryption_method=EncryptionMethod.AES_256,
                       permissions=AccessPermission.PRINT_LOW_RES | AccessPermission.PRINT_HIGH_RES)
    doc.add_page()
    doc.portada(d, n["autor"], n["creado"])
    for b in bloques:
        getattr(doc, b["t"])(b)
    for t, texto in (("Análisis", n["comentario"]), ("Conclusiones y recomendaciones", d.get("recomendaciones"))):
        if texto:
            doc.titulo(t, junto=16)
            doc.parrafo(texto)
    return bytes(doc.output())
