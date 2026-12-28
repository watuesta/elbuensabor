from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm
from django.core.exceptions import ValidationError

from . import intentos
from .models import normalizar_documento


class AvisoDeBloqueo:
    """Si el documento quedó bloqueado, lo dice en vez de «no coinciden»."""

    def get_invalid_login_error(self):
        minutos = intentos.minutos_de_bloqueo(self.cleaned_data.get("username"))
        if not minutos:
            return super().get_invalid_login_error()
        espera = "1 minuto" if minutos == 1 else f"{minutos} minutos"
        return ValidationError(
            f"Demasiados intentos. Espera {espera} o pídele al Super admin que te desbloquee.", code="bloqueado"
        )


class IngresoAdminForm(AvisoDeBloqueo, AdminAuthenticationForm):
    pass


class IngresoForm(AvisoDeBloqueo, AuthenticationForm):
    username = forms.CharField(
        label="Número de documento",
        max_length=25,
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username", "inputmode": "numeric", "placeholder": "Ej.: 1234567890"}),
    )
    error_messages = {
        "invalid_login": "El documento o la contraseña no coinciden. Revísalos e intenta de nuevo.",
        "inactive": "Este usuario está desactivado. Habla con el Super admin.",
    }


    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # AuthenticationForm toma el largo del modelo (15 dígitos); con puntos o espacios se escribe más.
        self.fields["username"].max_length = 25
        self.fields["username"].widget.attrs["maxlength"] = "25"

    def clean_username(self):
        # Se acepta con puntos o espacios: «1.234.567».
        return normalizar_documento(self.cleaned_data.get("username"))


class CrearContrasenaForm(SetPasswordForm):
    error_messages = {"password_mismatch": "Las dos contraseñas no coinciden."}

    def save(self, commit=True):
        usuario = super().save(commit)
        if commit:
            intentos.limpiar(usuario.documento)  # con contraseña nueva no sigue bloqueado
        return usuario
