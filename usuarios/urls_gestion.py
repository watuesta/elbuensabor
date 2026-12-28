from django.urls import path

from . import views

urlpatterns = [
    path("", views.UsuariosView.as_view(), name="usuarios"),
    path("<int:pk>/editar/", views.UsuariosView.as_view(), name="usuario_editar"),
    path("<int:pk>/desactivar/", views.desactivar_usuario, name="usuario_desactivar"),
    path("<int:pk>/enlace/", views.generar_enlace, name="usuario_enlace"),
    path("<int:pk>/desbloquear/", views.desbloquear_usuario, name="usuario_desbloquear"),
    path("buscar/", views.buscar_usuarios, name="buscar_usuarios"),
]
