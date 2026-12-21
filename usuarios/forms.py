from django import forms
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm

from .models import normalizar_documento


class IngresoForm(AuthenticationForm):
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
