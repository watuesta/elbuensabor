"""Íconos de línea del mockup (trazo de 1.8, 24×24). Se usan con {% icono "despachos" %}."""

from django.utils.html import format_html
from django.utils.safestring import mark_safe

TRAZOS = {
    "inicio": '<path d="M3 11l9-8 9 8M5.5 9v11h13V9M10 20v-6h4v6"/>',
    "resumen": '<path d="M4 20V11M10 20V5M16 20v-7M21 20H3"/>',
    "despachos": '<path d="M3 7l9-4 9 4v10l-9 4-9-4z"/><path d="M3 7l9 4 9-4M12 11v10"/>',
    # Moto de domicilios con su caja.
    "en_reparto": '<rect x="2" y="4" width="7" height="6" rx="1"/><circle cx="5" cy="17" r="3"/>'
    '<circle cx="19" cy="17" r="3"/><path d="M2.5 13H11l1.5 4H14c0-3 1.2-5.2 3.3-6.3M14 6h2.5L19 17"/>',
    "calendario": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "entregas": '<path d="M3 13h5l2 3h4l2-3h5"/><path d="M5.5 5h13L21 13v6H3v-6z"/>'
    '<path d="M12 3v8M9 8l3 3 3-3"/>',
    "ventas": '<path d="M4 4h16v4H4zM5 8v12h14V8"/><path d="M9 13h6M12 13v5"/>',
    "reportes": '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 17v-3M12 17v-6M15 17v-4"/>',
    "descargar": '<path d="M12 4v11M7 10l5 5 5-5M4 20h16"/>',
    "imprimir": '<path d="M7 9V3h10v6M7 17H4v-7h16v7h-3"/><path d="M7 14h10v7H7z"/>',
    "productos": '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.5"/>',
    "empleados": '<rect x="4" y="3" width="16" height="18" rx="2"/><circle cx="12" cy="10" r="3"/>'
    '<path d="M8 17c.8-1.6 2.2-2.5 4-2.5s3.2.9 4 2.5"/>',
    "clientes": '<path d="M3 9l1.5-5h15L21 9M4 9v11h16V9M3 9h18"/><path d="M9 20v-6h6v6"/>',
    "compras": '<circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/>'
    '<path d="M2 3h3l2.5 12h12L22 7H6"/>',
    "nomina": '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/>'
    '<path d="M6 9v6M18 9v6"/>',
    "gastos": '<path d="M5 3h14v18l-3-2-2 2-2-2-2 2-2-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    "usuarios": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6'
    'M16 4.5a3.5 3.5 0 0 1 0 7M18 14c2.3.6 3.5 2.8 3.5 6"/>',
    "mas": '<path d="M12 5v14M5 12h14"/>',
    "buscar": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    "chevron": '<path d="M6 9l6 6 6-6"/>',
    "editar": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M14 6l4 4"/>',
    "eliminar": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    "desactivar": '<circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/>',
    "persona": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
    "enlace": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/>'
    '<path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "copiar": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    "ver": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "cerrar": '<path d="M6 6l12 12M18 6L6 18"/>',
    "salir": '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>',
    "alerta": '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7"/>',
    "izquierda": '<path d="M15 6l-6 6 6 6"/>',
    "derecha": '<path d="M9 6l6 6-6 6"/>',
    "movimientos_caja": '<path d="M4 8h14M14 4l4 4-4 4M20 16H6M10 12l-4 4 4 4"/>',
    "proveedores": '<path d="M2 7h11v9H2zM13 10h4l4 4v2h-8"/><circle cx="6" cy="18" r="2"/><circle cx="17" cy="18" r="2"/><path d="M5 4h5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>',
    "ayuda": '<circle cx="12" cy="12" r="9"/><path d="M9.3 9.5a2.8 2.8 0 1 1 4.2 2.5c-1 .6-1.5 1.1-1.5 2.2M12 17v.3"/>',
    "reproducir": '<path d="M7 4.5v15l12-7.5z"/>',
    "candado": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
}


def svg_icono(nombre):
    trazo = TRAZOS.get(nombre)
    if trazo is None:
        return ""
    return format_html(
        '<svg class="icono" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>',
        mark_safe(trazo),
    )
