from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("cuenta/", include("usuarios.urls")),
    path("", include("catalogo.urls")),
    path("", include("personas.urls")),
    path("", include("operacion.urls")),
    path("", include("tablero.urls")),
    path("", include("finanzas.urls")),
    path("usuarios/", include("usuarios.urls_gestion")),
    path("", include("ayuda.urls")),
    path("", include("core.urls")),
]
