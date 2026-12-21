from django.urls import path

from . import views, views_calendario, views_entregas, views_ventas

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
    path("calendario/dia/<str:fecha>/", views_calendario.pedidos_del_dia, name="pedidos_dia"),
    path("calendario/<int:pk>/editar/", views_calendario.editar_pedido, name="pedido_editar"),
    path("calendario/<int:pk>/entregar/", views_calendario.entregar_pedido, name="pedido_entregar"),
    path("calendario/<int:pk>/cancelar/", views_calendario.cancelar_pedido, name="pedido_cancelar"),
    path("entregas/", views_entregas.entregas, name="entregas"),
    path("entregas/version/", views_entregas.version_entregas, name="entregas_version"),
    path("entregas/cuentas/<int:pk>/devoluciones/", views_entregas.guardar_devoluciones, name="entrega_devoluciones"),
    path("entregas/cuentas/<int:pk>/creditos/", views_entregas.agregar_credito, name="credito_agregar"),
    path("entregas/creditos/<int:pk>/editar/", views_entregas.editar_credito, name="credito_editar"),
    path("entregas/creditos/<int:pk>/quitar/", views_entregas.quitar_credito, name="credito_quitar"),
    path("entregas/creditos/<int:pk>/cobrar/", views_entregas.cobrar_credito, name="credito_cobrar"),
    path("entregas/recibir/", views_entregas.recibir, name="entrega_recibir"),
    path("entregas/comision/<int:empleado>/pagar/", views_entregas.pagar_comision, name="comision_pagar"),
    path("ventas/", views_ventas.ventas, name="ventas"),
    path("ventas/nueva/", views_ventas.nueva_venta, name="venta_nueva"),
    path("ventas/<int:pk>/", views_ventas.ver_venta, name="venta_ver"),
    path("ventas/<int:pk>/anular/", views_ventas.anular_venta, name="venta_anular"),
]
