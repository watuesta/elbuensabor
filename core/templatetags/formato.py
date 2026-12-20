from django import template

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
