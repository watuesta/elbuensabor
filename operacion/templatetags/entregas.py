from urllib.parse import quote

from django import template

register = template.Library()


@register.simple_tag
def entregas_url(nav, **cambios):
    """URL de Entregas con la navegación actual y algunos cambios. Un valor vacío o 0 quita el parámetro."""
    from operacion.views_entregas import url_entregas

    return url_entregas(**{**nav, **cambios})


@register.simple_tag
def entregas_volver(nav):
    """La página actual, lista para ir en `?volver=`. Codificar la salida de `entregas_url` no sirve:
    ya viene con «&amp;» y al volver se pierden todos los parámetros menos el primero."""
    from operacion.views_entregas import url_entregas

    return quote(url_entregas(**nav), safe="/")


@register.filter
def se_puede_cambiar(despacho, usuario):
    """Si el despacho y sus créditos se pueden cambiar: no recibido y, si está reabierto, solo quien reabre."""
    from core.permisos import puede

    cuenta = getattr(despacho, "cuenta", None)
    if cuenta is None:
        return True
    return not cuenta.recibida and (not cuenta.reabierta or puede(usuario, "entregas", "reabrir"))


@register.filter
def antiguedad(dias):
    if dias <= 0:
        return "Hoy"
    return f"Hace {dias} día{'s' if dias != 1 else ''}"
