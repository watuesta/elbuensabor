from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from catalogo.models import Producto
from core.campos import CampoCOP
from personas.models import Cliente, Empleado

from . import servicios
from .models import Credito, Pedido


class ElegidoEnCombobox(forms.ModelChoiceField):
    """Id que llega del combobox (campo oculto). Solo registros activos."""

    widget = forms.HiddenInput

    def __init__(self, queryset, mensaje, **kwargs):
        super().__init__(queryset=queryset, error_messages={"required": mensaje, "invalid_choice": mensaje}, **kwargs)


class PedidoForm(forms.ModelForm):
    # Solo productos con costo: si no, el pedido no se podría entregar después.
    producto = ElegidoEnCombobox(
        Producto.objects.filter(activo=True, costo_unitario__isnull=False),
        "Elige un producto de la lista (debe tener costo; si no lo tiene, pide a un Admin que lo registre).",
    )
    cliente = ElegidoEnCombobox(Cliente.objects.filter(activo=True), "Elige un cliente de la lista o créalo.")
    empleado = ElegidoEnCombobox(
        Empleado.objects.filter(activo=True, tipo=Empleado.Tipo.REPARTIDOR),
        "Elige el repartidor de la lista, o borra el nombre si aún no lo sabes.",
        required=False,  # se puede asignar después, antes de entregar
    )
    cantidad = forms.CharField(label="Cantidad")

    class Meta:
        model = Pedido
        fields = ["producto", "cantidad", "fecha_entrega", "hora_entrega", "cliente", "empleado"]
        widgets = {
            "fecha_entrega": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "hora_entrega": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # Al editar se acepta lo ya elegido aunque después se haya desactivado.
            for campo in ("producto", "cliente", "empleado"):
                modelo = self.fields[campo].queryset.model
                actual = modelo.objects.filter(pk=getattr(self.instance, f"{campo}_id"))
                self.fields[campo].queryset = (self.fields[campo].queryset | actual).distinct()
            self.initial["cantidad"] = f"{self.instance.cantidad.normalize():f}".replace(".", ",")
        else:
            self.initial.setdefault("cantidad", "1")

    CAMPOS_EDITABLES = ["producto", "cantidad", "fecha_entrega", "hora_entrega", "cliente", "empleado"]

    def clean_cantidad(self):
        return servicios.leer_cantidad(self.cleaned_data["cantidad"])

    def clean_empleado(self):
        empleado = self.cleaned_data["empleado"]
        # Un nombre escrito pero no elegido llega sin id: no se guarda en silencio sin repartidor.
        if empleado is None and self.data.get("empleado_texto", "").strip():
            raise ValidationError(self.fields["empleado"].error_messages["invalid_choice"])
        return empleado

    def clean_fecha_entrega(self):
        fecha = self.cleaned_data["fecha_entrega"]
        if fecha < timezone.localdate() and (self.instance.pk is None or fecha != self.instance.fecha_entrega):
            raise ValidationError("La fecha de entrega no puede ser anterior a hoy.")
        # TODO(decidir): ¿avisar cuando la fecha elegida es festivo?
        return fecha


class CreditoForm(forms.Form):
    """Venta a crédito en Entregas, paso 2."""

    cliente = ElegidoEnCombobox(Cliente.objects.filter(activo=True), "Elige un cliente de la lista o créalo.")
    valor = CampoCOP(label="Valor de la deuda", min_value=1, error_messages={
        "invalid": "Escribe el valor en pesos, sin decimales. Ej.: 20.000",
        "min_value": "El valor de la deuda debe ser mayor que cero.",
        "required": "Escribe el valor de la deuda.",
    })
    fecha = forms.DateField(label="Fecha", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    detalle = forms.CharField(
        label="Detalle", required=False, max_length=200,
        widget=forms.TextInput(attrs={"placeholder": "Ej.: 10 PAQUETE AREPA 300 X12"}),
    )

    def __init__(self, *args, credito=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["valor"].widget.attrs["placeholder"] = "0"
        if credito is not None:
            # Al editar se acepta el cliente ya elegido aunque después se haya desactivado.
            actual = Cliente.objects.filter(pk=credito.cliente_id)
            self.fields["cliente"].queryset = (self.fields["cliente"].queryset | actual).distinct()


class CreditoRepartoForm(CreditoForm):
    """Crédito desde En reparto: de lo despachado (todo o algunos productos) o un valor específico.

    La fecha es la del despacho. Gestión o Admin pueden marcarlo ya cobrado. Las cantidades por
    producto llegan como `cantidad_<item>` y las lee la vista (dependen del despacho).
    """

    TODO, PRODUCTOS, MONTO = "TODO", "PRODUCTOS", "MONTO"
    MODOS = [(TODO, "Todo el despacho"), (PRODUCTOS, "Algunos productos"), (MONTO, "Otro valor")]

    modo = forms.ChoiceField(choices=MODOS, initial=PRODUCTOS, error_messages={"required": "Elige qué quedó debiendo."})
    cobrado = forms.BooleanField(label="El negocio ya lo cobró", required=False)
    medio_pago = forms.ChoiceField(label="Medio del cobro", choices=Credito.Medio.choices, required=False)

    def __init__(self, *args, puede_cobrar=False, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["fecha"]
        self.fields["valor"].required = False
        self.fields["detalle"].widget.attrs["placeholder"] = "Ej.: paga el viernes"
        if not puede_cobrar:
            del self.fields["cobrado"], self.fields["medio_pago"]

    def clean(self):
        datos = super().clean()
        if datos.get("modo") == self.MONTO and not datos.get("valor"):
            self.add_error("valor", "Escribe el valor de la deuda.")
        if datos.get("cobrado") and not datos.get("medio_pago"):
            self.add_error("medio_pago", "Elige cómo se cobró: efectivo o transferencia.")
        return datos


class CobroCreditoForm(forms.Form):
    medio_pago = forms.ChoiceField(
        label="Medio del cobro", choices=Credito.Medio.choices,
        error_messages={"required": "Elige cómo se cobró: efectivo o transferencia.", "invalid_choice": "Elige efectivo o transferencia."},
    )
