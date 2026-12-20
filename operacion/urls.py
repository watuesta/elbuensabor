from django.urls import path

from . import views

urlpatterns = [
    path("despachos/", views.despachos, name="despachos"),
    path("despachos/agregar/", views.agregar_item, name="despacho_agregar"),
    path("despachos/items/<int:pk>/cantidad/", views.cambiar_cantidad, name="despacho_item_cantidad"),
    path("despachos/items/<int:pk>/quitar/", views.quitar_item, name="despacho_item_quitar"),
    path("despachos/<int:pk>/", views.ver_despacho, name="despacho_ver"),
    path("despachos/<int:pk>/editar/", views.editar_despacho, name="despacho_editar"),
    path("despachos/<int:pk>/despachar/", views.despachar, name="despacho_despachar"),
    path("en-reparto/", views.en_reparto, name="en_reparto"),
]
