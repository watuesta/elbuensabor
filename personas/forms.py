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
            "tipo",
            "primer_nombre",
            "segundo_nombre",
            "primer_apellido",
            "segundo_apellido",
            "apodo",
            "celular",
            "fecha_nacimiento",
            "porcentaje_ganancia",
        ]
        widgets = {
            "tipo": forms.RadioSelect,
            "primer_nombre": forms.TextInput(attrs={"placeholder": "Ej.: Juan"}),
            "apodo": forms.TextInput(attrs={"placeholder": "Ej.: Memín"}),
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
        self.fields["tipo"].choices = Empleado.Tipo.choices  # sin la opción vacía
        self.fields["tipo"].required = False  # si no llega, es repartidor (el caso común)
        # Solo los repartidores ganan comisión: para producción el porcentaje queda en 0.
        self.fields["porcentaje_ganancia"].required = False

    def clean_tipo(self):
        tipo = self.cleaned_data.get("tipo") or Empleado.Tipo.REPARTIDOR
        anterior = self.instance
        if anterior.pk and anterior.es_repartidor and tipo == Empleado.Tipo.PRODUCCION:
            from operacion import entregas  # evita la importación circular personas ↔ operacion

            if entregas.pendientes().filter(despacho__empleado=anterior).exists():
                raise forms.ValidationError("Tiene cuentas sin recibir en Entregas: recíbelas antes de pasarlo a Producción.")
            if entregas.saldo_comision(anterior) > 0:
                raise forms.ValidationError("Tiene ganancia acumulada sin pagar: págala en Entregas antes de pasarlo a Producción.")
        return tipo

    def clean(self):
        datos = super().clean()
        porcentaje = self.fields["porcentaje_ganancia"]
        if porcentaje.disabled:
            return datos
        if datos.get("tipo") == Empleado.Tipo.PRODUCCION:
            datos["porcentaje_ganancia"] = Decimal("0")
        elif datos.get("porcentaje_ganancia") is None and "porcentaje_ganancia" not in self.errors:
            self.add_error("porcentaje_ganancia", "Escribe el porcentaje de ganancia del repartidor.")
        return datos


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
        fields = ["primer_nombre", "primer_apellido", "telefono", "nombre_negocio"]
