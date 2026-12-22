"""Popups con HTMX: el mismo contenido como popup o, sin JavaScript, como página."""

from django.http import HttpResponse
from django.shortcuts import redirect, render, resolve_url
from django.utils.cache import patch_cache_control, patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme


def es_htmx(request):
    return request.headers.get("HX-Request") == "true"


def volver_seguro(request, valor, defecto):
    """Adónde regresar después de un popup: solo rutas de esta misma app."""
    if valor and valor.startswith("/") and url_has_allowed_host_and_scheme(
        valor, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return valor
    return defecto


def render_popup(request, plantilla, contexto, status=200):
    """Con HTMX devuelve solo el popup; sin JavaScript, una página con el mismo contenido."""
    contexto["base_popup"] = "componentes/modal.html" if es_htmx(request) else "componentes/modal_pagina.html"
    respuesta = render(request, plantilla, contexto, status=status)
    # La misma URL responde popup o página: el navegador no debe mostrar uno en lugar de la otra (p. ej. con Atrás).
    patch_vary_headers(respuesta, ["HX-Request"])
    if es_htmx(request):
        patch_cache_control(respuesta, no_store=True)
    return respuesta


def redirigir(request, destino):
    """Después de guardar: desde un popup se recarga la página de destino (HX-Redirect)."""
    if es_htmx(request):
        respuesta = HttpResponse()
        respuesta["HX-Redirect"] = resolve_url(destino)
        return respuesta
    return redirect(destino)
