from django import forms
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm


class IngresoForm(AuthenticationForm):
    username = forms.EmailField(
        label="Correo",
        widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "email"}),
    )
    error_messages = {
        "invalid_login": "El correo o la contraseña no coinciden. Revísalos e intenta de nuevo.",
        "inactive": "Este usuario está desactivado. Habla con el Super admin.",
    }


class CrearContrasenaForm(SetPasswordForm):
    error_messages = {"password_mismatch": "Las dos contraseñas no coinciden."}
