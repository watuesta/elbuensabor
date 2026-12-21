from django import forms

from .formato import formato_cop


class EntradaCOP(forms.TextInput):
    """Muestra el valor con punto de miles (3.000) y teclado numérico en el celular."""

    def __init__(self, attrs=None):
        super().__init__({"inputmode": "numeric", "autocomplete": "off", **(attrs or {})})

    def format_value(self, value):
        if value in (None, ""):
            return None
        if isinstance(value, str):
            # Lo que escribió el usuario (formulario con errores): se devuelve tal cual.
            return value
        try:
            return formato_cop(value).removeprefix("$")
        except (ValueError, ArithmeticError):
            return value


class CampoCOP(forms.IntegerField):
    """Pesos sin decimales. Acepta "3.000", "$3.000" o "3000"."""

    widget = EntradaCOP

    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 0)
        kwargs.setdefault("error_messages", {"invalid": "Escribe el valor en pesos, sin decimales. Ej.: 3.000"})
        super().__init__(**kwargs)

    def to_python(self, value):
        if isinstance(value, str):
            value = value.replace("$", "").replace(".", "").replace(" ", "").strip()
        return super().to_python(value)
