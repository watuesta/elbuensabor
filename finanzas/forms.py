from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.campos import CampoCOP
from personas.models import Empleado

from .models import Compra, Gasto, Movimiento, PagoNomina, Proveedor

FECHA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ["nombre", "telefono", "nota"]
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": "Ej.: Molinos del Tolima", "autocomplete": "off"}),
            "telefono": forms.TextInput(attrs={"placeholder": "300 000 0000", "inputmode": "tel"}),
            "nota": forms.TextInput(attrs={"placeholder": "Ej.: maíz amarillo y blanco"}),
        }


class ProveedorRapidoForm(forms.ModelForm):
    """Crear proveedor desde el buscador de Compras."""

    class Meta:
        model = Proveedor
        fields = ["nombre", "telefono"]


class ElegidoEnCombobox(forms.ModelChoiceField):
    widget = forms.HiddenInput

    def __init__(self, queryset, mensaje, **kwargs):
        super().__init__(queryset=queryset, error_messages={"required": mensaje, "invalid_choice": mensaje}, **kwargs)


class MovimientoForm(forms.ModelForm):
    """Base de Compras, Nómina y Gastos: fecha (hoy por defecto), valor en pesos, medio y nota."""

    valor = CampoCOP(label="Valor (COP)", min_value=1, error_messages={
        "invalid": "Escribe el valor en pesos, sin decimales. Ej.: 140.000",
        "min_value": "El valor debe ser mayor que cero.",
        "required": "Escribe el valor.",
    })
    COMBOBOX = {}  # campo -> (queryset base, mensaje)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["medio_pago"].choices = Movimiento.Medio.choices  # sin la opción vacía
        self.fields["medio_pago"].required = True
        self.fields["medio_pago"].error_messages["required"] = "Elige el medio de pago."
        if self.instance.pk is None:
            self.initial.setdefault("fecha", timezone.localdate())
        for campo, (queryset, mensaje) in self.COMBOBOX.items():
            if self.instance.pk:
                # Al editar se acepta lo ya elegido aunque después se haya desactivado.
                actual = queryset.model.objects.filter(pk=getattr(self.instance, f"{campo}_id"))
                queryset = (queryset | actual).distinct()
            self.fields[campo] = ElegidoEnCombobox(queryset, mensaje, label=self.fields[campo].label)

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha > timezone.localdate():
            raise ValidationError("La fecha no puede ser futura.")
        return fecha


WIDGETS = {
    "fecha": FECHA,
    "medio_pago": forms.RadioSelect,
    "nota": forms.TextInput(attrs={"placeholder": "Ej.: factura 1234"}),
}


class FacturaForm(MovimientoForm):
    """Compras y Gastos: pagada (lo normal) o por pagar, con fecha límite opcional. Solo pago total."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["medio_pago"].required = False  # se exige solo si está pagada (clean)
        self.fields["pagada"].label = "Ya está pagada"
        self.fields["fecha_limite"].help_text = "Si la factura la trae, verás cuántos días faltan."

    def clean(self):
        datos = super().clean()
        if datos.get("pagada"):
            if not datos.get("medio_pago"):
                self.add_error("medio_pago", "Elige el medio de pago.")
        else:
            datos["medio_pago"] = ""
            fecha, limite = datos.get("fecha"), datos.get("fecha_limite")
            if fecha and limite and limite < fecha:
                self.add_error("fecha_limite", "La fecha límite no puede ser anterior a la fecha de la factura.")
        return datos

    def save(self, commit=True):
        factura = self.instance
        if not factura.pagada:
            # Sin medio ni fecha de pago (el default del modelo no debe colarse como «Efectivo»).
            factura.medio_pago, factura.fecha_pago = "", None
        elif factura.fecha_pago is None:
            # Pagada al registrarla: el mismo día de la factura. Pagada al editarla después: hoy.
            factura.fecha_pago = factura.fecha if factura.pk is None else max(timezone.localdate(), factura.fecha)
        elif factura.fecha_pago < factura.fecha:
            # Se corrigió la fecha de una factura ya pagada: el pago no puede quedar antes de ella.
            factura.fecha_pago = factura.fecha
        return super().save(commit)


WIDGETS_FACTURA = {**WIDGETS, "fecha_limite": FECHA}
CAMPOS_FACTURA = ["valor", "pagada", "medio_pago", "fecha_limite", "nota"]


class PagoFacturaForm(forms.Form):
    """«Registrar pago» de una compra o gasto por pagar: el pago es total."""

    fecha_pago = forms.DateField(label="Fecha del pago", widget=FECHA)
    medio_pago = forms.ChoiceField(
        label="Medio de pago", choices=Movimiento.Medio.choices, widget=forms.RadioSelect,
        error_messages={"required": "Elige el medio de pago."},
    )

    def __init__(self, *args, factura, **kwargs):
        super().__init__(*args, **kwargs)
        self.factura = factura
        self.initial.setdefault("fecha_pago", timezone.localdate())

    def clean_fecha_pago(self):
        fecha = self.cleaned_data["fecha_pago"]
        if fecha > timezone.localdate():
            raise ValidationError("La fecha del pago no puede ser futura.")
        if fecha < self.factura.fecha:
            raise ValidationError("El pago no puede ser anterior a la fecha de la factura.")
        return fecha


class CompraForm(FacturaForm):
    COMBOBOX = {"proveedor": (Proveedor.objects.filter(activo=True), "Elige un proveedor de la lista o créalo.")}

    class Meta:
        model = Compra
        fields = ["fecha", "proveedor", "detalle", *CAMPOS_FACTURA]
        widgets = {**WIDGETS_FACTURA, "detalle": forms.TextInput(attrs={"placeholder": "Ej.: Maíz amarillo · 10 bultos"})}


class GastoForm(FacturaForm):
    class Meta:
        model = Gasto
        fields = ["fecha", "categoria", "detalle", *CAMPOS_FACTURA]
        widgets = {
            **WIDGETS_FACTURA,
            "categoria": forms.RadioSelect,
            "detalle": forms.TextInput(attrs={"placeholder": "Ej.: Energía de noviembre"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["categoria"].choices = Gasto.Categoria.choices


class PagoNominaForm(MovimientoForm):
    COMBOBOX = {
        "empleado": (
            Empleado.objects.filter(activo=True, tipo=Empleado.Tipo.PRODUCCION),
            "Elige un empleado de producción. A los repartidores se les paga en Entregas.",
        )
    }

    class Meta:
        model = PagoNomina
        fields = ["empleado", "concepto", "periodo_desde", "periodo_hasta", "fecha", "valor", "medio_pago", "nota"]
        widgets = {**WIDGETS, "concepto": forms.RadioSelect, "periodo_desde": FECHA, "periodo_hasta": FECHA}
        labels = {"fecha": "Fecha de pago"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["concepto"].choices = PagoNomina.Concepto.choices

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("periodo_desde"), datos.get("periodo_hasta")
        if desde and hasta and hasta < desde:
            self.add_error("periodo_hasta", "El periodo debe terminar después de empezar.")
        return datos
