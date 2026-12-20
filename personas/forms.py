from decimal import Decimal

from django import forms

from .models import Cliente, Empleado


class PorcentajeInput(forms.NumberInput):
    def format_value(self, value):
        if value in (None, ""):
            return None
        return f"{Decimal(str(value)).normalize():f}"


class EmpleadoForm(forms.ModelForm):
    class Meta:
        model = Empleado
        fields = [
            "primer_nombre",
            "segundo_nombre",
            "primer_apellido",
            "segundo_apellido",
            "celular",
            "fecha_nacimiento",
            "porcentaje_ganancia",
        ]
        widgets = {
            "primer_nombre": forms.TextInput(attrs={"placeholder": "Ej.: Juan"}),
            "celular": forms.TextInput(attrs={"placeholder": "300 000 0000", "inputmode": "tel"}),
            "fecha_nacimiento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "porcentaje_ganancia": PorcentajeInput(attrs={"step": "0.01", "min": "0", "max": "100", "placeholder": "20"}),
        }

    def __init__(self, *args, puede_cambiar_porcentaje=False, **kwargs):
        super().__init__(*args, **kwargs)
        # Al crear, quien registra el empleado escribe su porcentaje (cada uno puede tener uno distinto).
        # Después, solo Admin y Super admin lo cambian.
        if self.instance.pk is not None and not puede_cambiar_porcentaje:
            # Deshabilitado: Django ignora lo que llegue en el POST y conserva el valor guardado.
            self.fields["porcentaje_ganancia"].disabled = True


class ClienteForm(forms.ModelForm):
    class Meta:
        model = Cliente
        fields = [
            "primer_nombre",
            "segundo_nombre",
            "primer_apellido",
            "segundo_apellido",
            "telefono",
            "nombre_negocio",
            "direccion_negocio",
        ]
        widgets = {
            "telefono": forms.TextInput(attrs={"placeholder": "300 000 0000", "inputmode": "tel"}),
            "nombre_negocio": forms.TextInput(attrs={"placeholder": "Ej.: Tienda La Esquina"}),
            "direccion_negocio": forms.TextInput(attrs={"placeholder": "Calle, número, barrio"}),
        }


class ClienteRapidoForm(forms.ModelForm):
    """Crear cliente desde el buscador, sin salir de lo que se está haciendo."""

    class Meta:
        model = Cliente
        fields = ["primer_nombre", "primer_apellido", "telefono"]
