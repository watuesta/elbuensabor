from django.urls import path

from . import views

urlpatterns = [
    path("empleados/", views.EmpleadosView.as_view(), name="empleados"),
    path("empleados/<int:pk>/editar/", views.EmpleadosView.as_view(), name="empleado_editar"),
    path("empleados/<int:pk>/eliminar/", views.eliminar_empleado, name="empleado_eliminar"),
    path("clientes/", views.ClientesView.as_view(), name="clientes"),
    path("clientes/<int:pk>/editar/", views.ClientesView.as_view(), name="cliente_editar"),
    path("clientes/<int:pk>/eliminar/", views.eliminar_cliente, name="cliente_eliminar"),
    path("clientes/rapido/", views.cliente_rapido, name="cliente_rapido"),
    path("buscar/empleados/", views.buscar_empleados, name="buscar_empleados"),
    path("buscar/clientes/", views.buscar_clientes, name="buscar_clientes"),
]
