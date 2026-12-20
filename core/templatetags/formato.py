import os

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.templatetags.static import static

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
