from django.db.models import Q


def filtrar_por_texto(queryset, texto, campos):
    """Filtra por palabras, sin importar tildes ni mayúsculas.

    Cada palabra del texto debe aparecer en al menos uno de los campos:
    "juan gom" encuentra a "Juan Carlos Gómez".
    """
    for palabra in (texto or "").split():
        condicion = Q()
        for campo in campos:
            condicion |= Q(**{f"{campo}__unaccent__icontains": palabra})
        queryset = queryset.filter(condicion)
    return queryset
