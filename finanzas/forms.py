from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from core.campos import CampoCOP
from personas.models import Empleado

from . import caja, servicios
from .models import Compra, Gasto, Movimiento, MovimientoCaja, PagoNomina, Proveedor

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
    # Abono a un préstamo del empleado; vacío = no se descuenta.
    prestamo = forms.ModelChoiceField(
        queryset=MovimientoCaja.objects.filter(activo=True, tipo=MovimientoCaja.Tipo.PRESTAMO_OTORGADO),
        required=False, label="Préstamo",
    )
    abono_capital = CampoCOP(label="Abono a capital", required=False, max_value=caja.TOPE)
    abono_interes = CampoCOP(label="Abono a interés", required=False, max_value=caja.TOPE)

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
        actual = servicios.abono_de(self.instance)
        if actual:
            self.initial.update({
                "prestamo": actual.movimiento_id,
                "abono_capital": actual.capital or None, "abono_interes": actual.extra or None,
            })

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("periodo_desde"), datos.get("periodo_hasta")
        if desde and hasta and hasta < desde:
            self.add_error("periodo_hasta", "El periodo debe terminar después de empezar.")
        self._limpiar_abono(datos)
        return datos

    def _limpiar_abono(self, datos):
        capital, interes = datos.get("abono_capital") or 0, datos.get("abono_interes") or 0
        if datos.get("concepto") == PagoNomina.Concepto.ANTICIPO:
            capital = interes = 0  # el popup oculta los campos del abono
        datos["abono_capital"], datos["abono_interes"] = capital, interes
        empleado = datos.get("empleado")
        if (capital or interes) and not datos.get("prestamo") and empleado:
            posibles = list(self.fields["prestamo"].queryset.filter(empleado=empleado, estado="ABIERTO")[:2])
            if len(posibles) == 1:
                datos["prestamo"] = posibles[0]


# ───────── Movimientos de caja ─────────

Tipo = MovimientoCaja.Tipo
PESOS_MALOS = "Escribe el valor en pesos, sin decimales. Ej.: 140.000"


def campo_pesos(label, **kwargs):
    return CampoCOP(label=label, max_value=caja.TOPE, error_messages={
        "invalid": PESOS_MALOS, "max_value": "El valor es demasiado grande.", "required": "Escribe el valor.",
        "min_value": "El valor debe ser mayor que cero.",
    }, **kwargs)


class MovimientoCajaForm(forms.ModelForm):
    """El popup muestra los campos según el tipo; lo que no aplica al tipo se descarta aquí."""

    EMPLEADO, TERCERO = "EMPLEADO", "TERCERO"
    a_quien = forms.ChoiceField(
        label="A quién", choices=[(EMPLEADO, "A un empleado"), (TERCERO, "A un tercero")], required=False,
        widget=forms.RadioSelect,
    )
    valor = campo_pesos("Valor (COP)", min_value=1)
    empleado = ElegidoEnCombobox(
        Empleado.objects.filter(activo=True), "Elige un empleado de la lista.", required=False, label="Empleado"
    )

    class Meta:
        model = MovimientoCaja
        fields = ["tipo", "fecha", "valor", "medio_pago", "empleado", "persona", "meses", "interes_mensual",
                  "primera_cuota", "nota"]
        widgets = {
            "tipo": forms.RadioSelect,
            "fecha": FECHA,
            "medio_pago": forms.RadioSelect,
            "persona": forms.TextInput(attrs={"autocomplete": "off", "list": "personas-caja"}),
            "meses": forms.NumberInput(attrs={"min": 1, "max": 120, "inputmode": "numeric", "placeholder": "Sin plazo"}),
            "interes_mensual": forms.NumberInput(attrs={"min": 0, "max": 100, "step": "0.01", "inputmode": "decimal", "placeholder": "0"}),
            "primera_cuota": FECHA,
            "nota": forms.TextInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tipo"].choices = Tipo.choices
        self.fields["medio_pago"].choices = MovimientoCaja.Medio.choices
        self.fields["medio_pago"].error_messages["required"] = "Elige efectivo o banco."
        if self.instance.pk is None:
            self.initial.setdefault("fecha", timezone.localdate())
            self.initial.setdefault("a_quien", self.EMPLEADO)
        else:
            self.initial["a_quien"] = self.EMPLEADO if self.instance.empleado_id else self.TERCERO
            # Al editar se acepta el empleado ya elegido aunque después se haya desactivado.
            self.fields["empleado"].queryset = Empleado.objects.filter(
                Q(activo=True) | Q(pk=self.instance.empleado_id)
            )

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha > timezone.localdate():
            raise ValidationError("La fecha no puede ser futura.")
        return fecha

    def clean(self):
        datos = super().clean()
        tipo = datos.get("tipo")
        if not tipo:
            return datos
        if tipo == Tipo.PRESTAMO_OTORGADO:
            if datos.get("a_quien") == self.TERCERO:
                datos["empleado"] = None
                if not datos.get("persona"):
                    self.add_error("persona", "Escribe a quién se le prestó.")
            else:
                datos["persona"] = ""
                if not datos.get("empleado") and "empleado" not in self.errors:
                    self.add_error("empleado", "Elige el empleado.")
        else:
            datos["empleado"] = None
            if tipo in (*MovimientoCaja.COLOCACIONES, Tipo.AHORRO, Tipo.PRESTAMO_RECIBIDO) and not datos.get("persona"):
                self.add_error("persona", "Escribe quién prestó." if tipo == Tipo.PRESTAMO_RECIBIDO else "Escribe el destino.")
        self._limpiar_cuotas(datos, tipo)
        return datos

    def _limpiar_cuotas(self, datos, tipo):
        meses, interes, primera = datos.get("meses"), datos.get("interes_mensual"), datos.get("primera_cuota")
        if tipo not in MovimientoCaja.PRESTAMOS:
            datos["meses"] = datos["interes_mensual"] = datos["primera_cuota"] = None
            return
        if not meses:
            if interes and "meses" not in self.errors:
                self.add_error("meses", "Para cobrar interés escribe a cuántos meses es.")
            datos["primera_cuota"] = None
            return
        if interes is None:
            datos["interes_mensual"] = 0
        if datos.get("valor") and datos["valor"] < meses:
            self.add_error("meses", "Son demasiados meses para ese valor.")
        if primera and datos.get("fecha") and primera < datos["fecha"]:
            self.add_error("primera_cuota", "La primera cuota no puede ser antes del préstamo.")


class AbonoForm(forms.Form):
    """«Registrar devolución» (inversión), «Registrar abono» (préstamos) o agregar y sacar de un ahorro."""

    fecha = forms.DateField(label="Fecha", widget=FECHA)
    medio_pago = forms.ChoiceField(
        label="Medio", choices=MovimientoCaja.Medio.choices, widget=forms.RadioSelect,
        error_messages={"required": "Elige efectivo o banco."},
    )
    nota = forms.CharField(label="Nota", max_length=200, required=False)

    def __init__(self, *args, movimiento, abono=None, **kwargs):
        super().__init__(*args, **kwargs)
        if movimiento.es_ahorro:
            self.fields["monto"] = campo_pesos("Valor (COP)", min_value=1)
        elif movimiento.es_colocacion:
            self.fields["monto"] = campo_pesos("Cuánto volvió (COP)", min_value=1)
        else:
            self.fields["capital"] = campo_pesos("Capital (COP)", required=False)
            self.fields["interes"] = campo_pesos("Interés (COP)", required=False)
        self.order_fields(["fecha", "monto", "capital", "interes", "medio_pago", "nota"])
        if abono:
            self.initial.update({
                "fecha": abono.fecha, "medio_pago": abono.medio_pago, "nota": abono.nota,
                "monto": abono.total, "capital": abono.capital + abono.recuperado, "interes": abono.extra,
            })
            return
        self.initial.update({"fecha": timezone.localdate(), "medio_pago": movimiento.medio_pago})
        if movimiento.es_prestamo and not movimiento.cerrado:
            capital, interes = caja.cuota_sugerida(movimiento)
            self.initial.update({"capital": capital or None, "interes": interes})


class CierreForm(forms.Form):
    fecha = forms.DateField(label="Fecha del cierre", widget=FECHA)
    motivo = forms.CharField(label="Motivo", max_length=200, required=False, widget=forms.TextInput(
        attrs={"placeholder": "Ej.: ya no se va a cobrar", "autocomplete": "off"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("fecha", timezone.localdate())
