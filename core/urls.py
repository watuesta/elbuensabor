from django.urls import path

from . import views

# Rutas de cada sección. Mientras una fase no la construye, muestra "en construcción".
SECCIONES = {
    "resumen": "resumen/",
    "despachos": "despachos/",
    "en_reparto": "en-reparto/",
    "calendario": "calendario/",
    "entregas": "entregas/",
    "productos": "productos/",
    "empleados": "empleados/",
    "clientes": "clientes/",
    "compras": "compras/",
    "nomina": "nomina/",
    "gastos": "gastos/",
    "usuarios": "usuarios/",
}

urlpatterns = [path("", views.inicio, name="inicio")] + [
    path(ruta, views.en_construccion(vista), name=vista) for vista, ruta in SECCIONES.items()
]
