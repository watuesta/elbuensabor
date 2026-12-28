from django.urls import path

from . import views, views_caja

urlpatterns = [
    path("compras/", views.ComprasView.as_view(), name="compras"),
    path("compras/<int:pk>/editar/", views.ComprasView.as_view(), name="compra_editar"),
    path("compras/<int:pk>/eliminar/", views.eliminar_compra, name="compra_eliminar"),
    path("compras/<int:pk>/pagar/", views.pagar_compra, name="compra_pagar"),
    path("nomina/", views.NominaView.as_view(), name="nomina"),
    path("nomina/<int:pk>/editar/", views.NominaView.as_view(), name="pago_editar"),
    path("nomina/<int:pk>/eliminar/", views.eliminar_pago, name="pago_eliminar"),
    path("gastos/", views.GastosView.as_view(), name="gastos"),
    path("gastos/<int:pk>/editar/", views.GastosView.as_view(), name="gasto_editar"),
    path("gastos/<int:pk>/eliminar/", views.eliminar_gasto, name="gasto_eliminar"),
    path("gastos/<int:pk>/pagar/", views.pagar_gasto, name="gasto_pagar"),
    path("movimientos-caja/", views_caja.MovimientosCajaView.as_view(), name="movimientos_caja"),
    path("movimientos-caja/<int:pk>/", views_caja.movimiento_caja, name="movimiento_caja"),
    path("movimientos-caja/<int:pk>/editar/", views_caja.MovimientosCajaView.as_view(), name="movimiento_caja_editar"),
    path("movimientos-caja/<int:pk>/eliminar/", views_caja.eliminar_movimiento, name="movimiento_caja_eliminar"),
    path("movimientos-caja/<int:pk>/abono/", views_caja.abono, name="abono_caja"),
    path("movimientos-caja/<int:pk>/abono/<int:abono_pk>/", views_caja.abono, name="abono_caja_editar"),
    path("movimientos-caja/<int:pk>/abono/<int:abono_pk>/eliminar/", views_caja.eliminar_abono, name="abono_caja_eliminar"),
    path("movimientos-caja/<int:pk>/cerrar/", views_caja.cerrar, name="movimiento_caja_cerrar"),
    path("movimientos-caja/<int:pk>/deshacer-cierre/", views_caja.deshacer_cierre, name="movimiento_caja_deshacer"),
    path("proveedores/", views.ProveedoresView.as_view(), name="proveedores"),
    path("proveedores/<int:pk>/editar/", views.ProveedoresView.as_view(), name="proveedor_editar"),
    path("proveedores/<int:pk>/eliminar/", views.eliminar_proveedor, name="proveedor_eliminar"),
    path("proveedores/rapido/", views.proveedor_rapido, name="proveedor_rapido"),
    path("buscar/proveedores/", views.buscar_proveedores, name="buscar_proveedores"),
]
