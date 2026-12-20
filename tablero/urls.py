from django.urls import path

from . import views

urlpatterns = [
    path("resumen/", views.resumen, name="resumen"),
    path("reportes/", views.reportes_vista, name="reportes"),
]
