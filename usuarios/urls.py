from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.views.generic import TemplateView

from .forms import CrearContrasenaForm, IngresoForm

urlpatterns = [
    path(
        "ingresar/",
        auth_views.LoginView.as_view(
            authentication_form=IngresoForm, redirect_authenticated_user=True
        ),
        name="login",
    ),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    # Sin correo configurado: quien olvidó la contraseña le pide un enlace nuevo al Super admin.
    path(
        "recuperar/",
        TemplateView.as_view(template_name="registration/recuperar.html"),
        name="recuperar_contrasena",
    ),
    path(
        "crear-contrasena/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            form_class=CrearContrasenaForm,
            template_name="registration/crear_contrasena.html",
            success_url=reverse_lazy("contrasena_lista"),
        ),
        name="crear_contrasena",
    ),
    path(
        "contrasena-lista/",
        TemplateView.as_view(template_name="registration/contrasena_lista.html"),
        name="contrasena_lista",
    ),
]
