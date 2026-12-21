"""Paginación de listas en pantalla (Reportes, Pedidos programados)."""

from django.core.paginator import Paginator


def paginar(lista, numero, por_pagina):
    """(página, números para la barra). Números alrededor de la actual: 1 … 14 15 16 … 20.

    Un número raro o fuera de rango da la primera o la última página, nunca un error.
    """
    pagina = Paginator(lista, por_pagina).get_page(numero)
    return pagina, list(pagina.paginator.get_elided_page_range(pagina.number, on_each_side=1, on_ends=1))
