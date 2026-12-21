"""Reportes en Excel (.xlsx) con la marca: vinotinto, dorado y crema (static/css/tokens.css)."""

from datetime import date
from decimal import Decimal
from io import BytesIO

from django.utils.formats import date_format
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import reportes

VINOTINTO, VINOTINTO_900, DORADO, CREMA = "7A0E1D", "3B0710", "D4A229", "F6E3B4"
FONDO, TOTALES, BORDE, ERROR = "FBF6EA", "FDF7E6", "EFE3C8", "B00020"
FUENTE = "Montserrat"  # la de la marca; si el equipo no la tiene, Excel usa una parecida

FORMATO_PESOS = '"$"#,##0;-"$"#,##0'  # negativos en el rojo de la marca (color de la fuente); los miles según el idioma de Excel
FORMATO_ENTERO, FORMATO_DECIMAL = "#,##0", "#,##0.0#"  # sin punto suelto en los enteros
FORMATO_FECHA = "dd/mm/yyyy"
FILA_CABEZA = 5  # filas 1–3: marca, título y periodo; 4 en blanco


def _relleno(color):
    return PatternFill("solid", start_color=color, end_color=color)


def nombre_hoja(titulo):
    """Excel no admite ciertos caracteres ni más de 31 en el nombre de la hoja."""
    limpio = "".join(c for c in titulo if c not in '[]:*?/\\')
    return limpio[:31] or "Reporte"


def libro(reporte, desde, hasta, generado, usuario, hoy=None):
    """Devuelve los bytes del .xlsx del reporte."""
    wb = Workbook()
    hoja = wb.active
    hoja.title = nombre_hoja(reporte.titulo)
    columnas = reporte.columnas
    ancho = max(len(columnas), 2)
    ultima = get_column_letter(ancho)

    # Encabezado con la marca.
    hoja.merge_cells(f"A1:{ultima}1")
    hoja["A1"] = "Arepas El Buen Sabor del Tolima"
    hoja["A1"].font = Font(name=FUENTE, bold=True, size=16, color=CREMA)
    hoja["A1"].alignment = Alignment(vertical="center", indent=1)
    for col in range(1, ancho + 1):
        hoja.cell(row=1, column=col).fill = _relleno(VINOTINTO)
    hoja.row_dimensions[1].height = 34

    hoja.merge_cells(f"A2:{ultima}2")
    hoja["A2"] = reporte.titulo
    hoja["A2"].font = Font(name=FUENTE, bold=True, size=13, color=VINOTINTO)
    hoja["A2"].alignment = Alignment(vertical="center", indent=1)
    hoja.row_dimensions[2].height = 24

    largo, corto = "j \\d\\e F \\d\\e Y", "j \\d\\e F"
    if not reporte.usa_periodo:
        periodo = "A hoy, " + date_format(hoy or generado.date(), largo)  # el dato es de hoy, no del periodo
    elif desde == hasta:
        periodo = date_format(desde, largo)
    else:
        periodo = f"Del {date_format(desde, corto)} al {date_format(hasta, largo)}"
    hoja.merge_cells(f"A3:{ultima}3")
    hoja["A3"] = f"{periodo} · {reporte.descripcion} Generado el {date_format(generado, 'j b Y, g:i a')} por {usuario}."
    hoja["A3"].font = Font(name=FUENTE, size=9, color="6B5A52")
    hoja["A3"].alignment = Alignment(vertical="center", indent=1, wrap_text=True)
    hoja.row_dimensions[3].height = 30

    # Tabla.
    linea = Side(style="thin", color=BORDE)
    borde = Border(bottom=linea)
    for i, columna in enumerate(columnas, start=1):
        celda = hoja.cell(row=FILA_CABEZA, column=i, value=columna.titulo)
        celda.font = Font(name=FUENTE, bold=True, size=10, color=VINOTINTO_900)
        celda.fill = _relleno(CREMA)
        celda.border = Border(bottom=Side(style="medium", color=DORADO))
        celda.alignment = Alignment(horizontal="right" if columna.tipo in (reportes.PESOS, reportes.NUMERO) else "left",
                                    vertical="center", wrap_text=True)
    hoja.row_dimensions[FILA_CABEZA].height = 30

    anchos = [len(c.titulo) + 2 for c in columnas]
    fila = FILA_CABEZA
    for n, datos in enumerate(reporte.filas):
        fila += 1
        for i, (valor, columna) in enumerate(zip(datos, columnas), start=1):
            celda = _escribir(hoja, fila, i, valor, columna.tipo)
            celda.font = Font(name=FUENTE, size=10, color=ERROR if _negativo(valor, columna.tipo) else "2A1A17")
            celda.border = borde
            if n % 2:
                celda.fill = _relleno(FONDO)
            anchos[i - 1] = max(anchos[i - 1], _largo(valor, columna.tipo))

    if reporte.totales:
        fila += 1
        for i, (valor, columna) in enumerate(zip(reporte.totales, columnas), start=1):
            tipo = reportes.TEXTO if i == 1 else columna.tipo  # «Total» va en la primera columna
            celda = _escribir(hoja, fila, i, valor, tipo)
            celda.font = Font(name=FUENTE, bold=True, size=10, color=ERROR if _negativo(valor, tipo) else VINOTINTO_900)
            celda.fill = _relleno(TOTALES)
            celda.border = Border(top=Side(style="medium", color=VINOTINTO))
            anchos[i - 1] = max(anchos[i - 1], _largo(valor, tipo))

    if not reporte.filas:
        hoja.cell(row=FILA_CABEZA + 1, column=1, value="No hay datos para este reporte en el periodo elegido.").font = Font(
            name=FUENTE, italic=True, size=10, color="6B5A52")

    for i, largo in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = min(max(largo + 2, 10), 48)
    hoja.freeze_panes = hoja.cell(row=FILA_CABEZA + 1, column=1)
    if reporte.filas:
        hoja.auto_filter.ref = f"A{FILA_CABEZA}:{get_column_letter(len(columnas))}{FILA_CABEZA + len(reporte.filas)}"
    hoja.sheet_view.showGridLines = False
    hoja.page_setup.orientation = "landscape" if len(columnas) > 5 else "portrait"
    hoja.page_setup.fitToWidth, hoja.page_setup.fitToHeight = 1, 0
    hoja.sheet_properties.pageSetUpPr.fitToPage = True
    hoja.print_title_rows = f"{FILA_CABEZA}:{FILA_CABEZA}"

    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


def _escribir(hoja, fila, columna, valor, tipo):
    celda = hoja.cell(row=fila, column=columna)
    if valor is None or valor == "":
        return celda
    if isinstance(valor, str):
        # Caracteres de control (pegados desde Word, por ejemplo) que Excel no admite.
        celda.value = ILLEGAL_CHARACTERS_RE.sub("", valor)
        celda.data_type = "s"  # siempre texto: un nombre que empiece por «=» no se vuelve fórmula
    else:
        celda.value = float(valor) if isinstance(valor, Decimal) else valor
    if tipo == reportes.PESOS:
        celda.number_format = FORMATO_PESOS
        celda.alignment = Alignment(horizontal="right")
    elif tipo == reportes.NUMERO:
        celda.number_format = FORMATO_ENTERO if float(valor).is_integer() else FORMATO_DECIMAL
        celda.alignment = Alignment(horizontal="right")
    elif tipo == reportes.FECHA and isinstance(valor, date):
        celda.number_format = FORMATO_FECHA
        celda.alignment = Alignment(horizontal="left")
    return celda


def _negativo(valor, tipo):
    return tipo == reportes.PESOS and isinstance(valor, (int, float, Decimal)) and valor < 0


def _largo(valor, tipo):
    if valor is None:
        return 0
    if tipo == reportes.PESOS:
        return len(f"${abs(int(valor)):,}") + (1 if valor < 0 else 0)
    if tipo == reportes.FECHA:
        return 10
    return len(str(valor))
