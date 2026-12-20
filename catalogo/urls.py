from django.urls import path

from . import views

urlpatterns = [
    path("productos/", views.ProductosView.as_view(), name="productos"),
    path("productos/<int:pk>/editar/", views.ProductosView.as_view(), name="producto_editar"),
    path("productos/<int:pk>/eliminar/", views.eliminar_producto, name="producto_eliminar"),
    path("buscar/productos/", views.buscar_productos, name="buscar_productos"),
]
