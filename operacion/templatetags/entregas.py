from django import template

register = template.Library()


@register.simple_tag
def entregas_url(nav, **cambios):
    """URL de Entregas con la navegación actual y algunos cambios. Un valor vacío o 0 quita el parámetro."""
    from operacion.views_entregas import url_entregas

    return url_entregas(**{**nav, **cambios})


@register.filter
def antiguedad(dias):
    if dias <= 0:
        return "Hoy"
    return f"Hace {dias} día{'s' if dias != 1 else ''}"
