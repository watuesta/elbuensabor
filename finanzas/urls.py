from django.urls import path

from . import views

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
    path("proveedores/", views.ProveedoresView.as_view(), name="proveedores"),
    path("proveedores/<int:pk>/editar/", views.ProveedoresView.as_view(), name="proveedor_editar"),
    path("proveedores/<int:pk>/eliminar/", views.eliminar_proveedor, name="proveedor_eliminar"),
    path("proveedores/rapido/", views.proveedor_rapido, name="proveedor_rapido"),
    path("buscar/proveedores/", views.buscar_proveedores, name="buscar_proveedores"),
]
