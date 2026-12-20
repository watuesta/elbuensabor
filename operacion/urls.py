from django.urls import path

from . import views, views_calendario

urlpatterns = [
    path("despachos/", views.despachos, name="despachos"),
    path("despachos/agregar/", views.agregar_item, name="despacho_agregar"),
    path("despachos/items/<int:pk>/cantidad/", views.cambiar_cantidad, name="despacho_item_cantidad"),
    path("despachos/items/<int:pk>/quitar/", views.quitar_item, name="despacho_item_quitar"),
    path("despachos/<int:pk>/", views.ver_despacho, name="despacho_ver"),
    path("despachos/<int:pk>/editar/", views.editar_despacho, name="despacho_editar"),
    path("despachos/<int:pk>/despachar/", views.despachar, name="despacho_despachar"),
    path("en-reparto/", views.en_reparto, name="en_reparto"),
    path("calendario/", views_calendario.calendario_vista, name="calendario"),
    path("calendario/programar/", views_calendario.programar_pedido, name="pedido_programar"),
    path("calendario/<int:pk>/", views_calendario.ver_pedido, name="pedido_ver"),
    path("calendario/<int:pk>/editar/", views_calendario.editar_pedido, name="pedido_editar"),
    path("calendario/<int:pk>/entregar/", views_calendario.entregar_pedido, name="pedido_entregar"),
    path("calendario/<int:pk>/cancelar/", views_calendario.cancelar_pedido, name="pedido_cancelar"),
]
