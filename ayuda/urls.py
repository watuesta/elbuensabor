from django.urls import path

from . import views

urlpatterns = [
    path("ayuda/", views.indice, name="ayuda"),
    path("ayuda/<slug:slug>/", views.guia, name="ayuda_guia"),
]
