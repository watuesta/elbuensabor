from django import template

from core.formato import formato_cop
from core.iconos import svg_icono

register = template.Library()


@register.filter
def cop(valor):
    return formato_cop(valor)


@register.simple_tag
def icono(nombre):
    return svg_icono(nombre)
