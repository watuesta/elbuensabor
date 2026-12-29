import os

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from core.formato import formato_cantidad, formato_cop, formato_porcentaje
from core.iconos import svg_icono

register = template.Library()


@register.filter
def cop(valor):
    return formato_cop(valor)


@register.filter
def cantidad(valor):
    return formato_cantidad(valor)


@register.filter
def porcentaje(valor):
    return formato_porcentaje(valor)


@register.filter
def hora_registro(momento, fecha):
    """La hora en que se registró un pago. Si se anotó otro día distinto al del pago, lo dice, para que la
    hora no engañe: «registrado el 28 dic, 3:45 p.m.»."""
    if not momento:
        return ""
    momento = timezone.localtime(momento)
    hora = date_format(momento, "g:i a")
    return hora if momento.date() == fecha else f"registrado el {date_format(momento, 'j b')}, {hora}"


@register.simple_tag
def icono(nombre):
    return svg_icono(nombre)


@register.simple_tag
def estatico(ruta):
    """Como {% static %}, pero en desarrollo agrega ?v=<fecha de modificación> al archivo.

    Así el navegador no se queda con un CSS o JS viejo después de un cambio. En producción los
    nombres ya llevan un hash (ManifestStaticFilesStorage) y no hace falta.
    """
    url = static(ruta)
    if settings.DEBUG:
        archivo = finders.find(ruta)
        if archivo:
            url += f"?v={int(os.path.getmtime(archivo))}"
    return url


@register.simple_tag
def celda_reporte(valor, columnas, indice, total=False):
    """Una celda de un reporte (tablero/reportes.py) con el formato de su columna."""
    tipo = columnas[indice].tipo
    etiqueta = "th" if total and indice == 0 else "td"
    alcance = ' scope="row"' if etiqueta == "th" else ""
    if valor is None or valor == "":
        return format_html("<{0}{1}></{0}>", etiqueta, mark_safe(alcance))
    if total and indice == 0:
        tipo = "texto"  # la etiqueta «Total» va en la primera columna, sea del tipo que sea
    if tipo == "pesos":
        clase = "num nowrap dinero--reporte" + (" negativo" if valor < 0 else "")
        return format_html('<{0} class="{1}">{2}</{0}>', etiqueta, clase, formato_cop(valor))
    if tipo == "numero":
        return format_html('<{0} class="num">{1}</{0}>', etiqueta, formato_cantidad(valor))
    if tipo == "fecha" and hasattr(valor, "year"):
        return format_html('<{0} class="nowrap">{1}</{0}>', etiqueta, date_format(valor, "j b Y"))
    return format_html("<{0}{1}>{2}</{0}>", etiqueta, mark_safe(alcance), valor)
