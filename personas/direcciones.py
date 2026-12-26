"""Direcciones colombianas: armado del texto y enlaces de Google Maps (sin API key).

`static/js/app.js` (direccionCliente) repite estas reglas para la vista previa: cambiar las dos.
"""

from urllib.parse import quote, urlsplit

from django.core.exceptions import ValidationError

BUSQUEDA_MAPS = "https://www.google.com/maps/search/?api=1&query="

# Dominio -> comienzo de ruta que se acepta en un enlace pegado.
_RUTAS_MAPS = {
    "maps.app.goo.gl": "/",
    "goo.gl": "/maps/",
    "maps.google.com": "/maps",
    "maps.google.com.co": "/maps",
    "google.com": "/maps",
    "www.google.com": "/maps",
    "google.com.co": "/maps",
    "www.google.com.co": "/maps",
}


def url_busqueda(texto):
    return BUSQUEDA_MAPS + quote(texto, safe="")


def validar_enlace_maps(valor):
    """Solo enlaces https de Google Maps: otras personas los van a tocar."""
    error = ValidationError("Pega un enlace de Google Maps que empiece por https:// (botón «Compartir» de Maps).")
    if any(c.isspace() or c == "\\" for c in valor):
        raise error
    try:
        partes = urlsplit(valor)
    except ValueError:
        raise error
    ruta = _RUTAS_MAPS.get(partes.netloc.lower())  # con usuario o puerto no coincide
    if partes.scheme != "https" or ruta is None or ".." in partes.path or "%2e" in partes.path.lower():
        raise error
    if ruta == "/maps":
        valida = partes.path == ruta or partes.path.startswith("/maps/")
        if partes.netloc.lower().startswith("maps.") and partes.path in ("", "/"):
            valida = bool(partes.query)  # maps.google.com/?q=… (no /url?q=…, que redirige afuera)
    else:
        valida = partes.path.startswith(ruta) and len(partes.path + partes.query) > len(ruta)
    if not valida:
        raise error
