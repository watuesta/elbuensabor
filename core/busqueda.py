from django.db.models import Q

from .codigos import buscar_codigo


def filtrar_por_texto(queryset, texto, campos):
    """Filtra por palabras, sin importar tildes ni mayúsculas.

    Cada palabra del texto debe aparecer en al menos uno de los campos:
    "juan gom" encuentra a "Juan Carlos Gómez". Un código del modelo («EM-1002») encuentra ese registro.
    """
    pk, resto = buscar_codigo(queryset.model, texto)
    todas = Q()
    for palabra in resto.split():
        condicion = Q()
        for campo in campos:
            condicion |= Q(**{f"{campo}__unaccent__icontains": palabra})
        todas &= condicion
    if pk is None:
        return queryset.filter(todas)
    if resto == texto:  # sin guion: el código, o el texto tal cual
        return queryset.filter(Q(pk=pk) | todas)
    return queryset.filter(todas, pk=pk)
