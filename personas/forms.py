import re
from decimal import Decimal

from django import forms

from .models import Cliente, Empleado, FormatoDireccion, Sector, TipoVia

MUNICIPIO_POR_DEFECTO = "Ibagué"
CAMPOS_VIA = ("via_tipo", "via_numero", "via_cruce", "via_placa")
CAMPOS_NUMEROS = ("via_numero", "via_cruce", "via_placa")
CAMPOS_SECTOR = tuple(f"{nombre}_sector" for nombre in CAMPOS_NUMEROS)
CAMPOS_LUGAR = ("complemento", "barrio", "municipio", "indicaciones", "enlace_maps")
CAMPOS_DIRECCION = (*CAMPOS_VIA, *CAMPOS_SECTOR, *CAMPOS_LUGAR)
# «44 Sur» escrito en la casilla: el Sur o Este va en su selector (si no, saldría repetido).
SECTOR_ESCRITO = re.compile(r"^(.*\d.*?)\s*(?<![a-z])(sur|este)\.?$", re.IGNORECASE)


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


CAMPOS_FORM_DIRECCION = ("formato_direccion", *CAMPOS_DIRECCION)


class DireccionForm(forms.ModelForm):
    """La dirección por campos, para el catálogo de Clientes y la creación desde el buscador."""

    class Meta:
        model = Cliente
        fields = CAMPOS_FORM_DIRECCION
        labels = {"barrio": "Barrio o vereda", "indicaciones": "Indicaciones para llegar"}
        widgets = {
            "formato_direccion": forms.RadioSelect,
            "via_numero": forms.TextInput(attrs={"placeholder": "10A Bis"}),
            "via_cruce": forms.TextInput(attrs={"placeholder": "5"}),
            "via_placa": forms.TextInput(attrs={"placeholder": "20"}),
            "complemento": forms.TextInput(attrs={"placeholder": "Ej.: Local 2"}),
            "indicaciones": forms.TextInput(attrs={"placeholder": "Ej.: portón verde, junto a la iglesia"}),
            "enlace_maps": forms.TextInput(attrs={"placeholder": "https://maps.app.goo.gl/…", "inputmode": "url"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["formato_direccion"].choices = FormatoDireccion.choices  # sin la opción vacía
        self.fields["via_tipo"].choices = [("", "Elige…"), *TipoVia.choices]
        for nombre in CAMPOS_SECTOR:
            self.fields[nombre].choices = [("", "—"), *Sector.choices]
        if not self.instance.formato_direccion:
            self.initial["formato_direccion"] = FormatoDireccion.NOMENCLATURA
            self.initial["municipio"] = MUNICIPIO_POR_DEFECTO
        # Cada campo alimenta la vista previa (personas/_direccion_campos.html).
        for nombre in ("formato_direccion", *CAMPOS_DIRECCION):
            self.fields[nombre].widget.attrs["x-model"] = nombre

    @property
    def datos_direccion(self):
        """Estado inicial de la vista previa: lo escrito o lo guardado."""
        datos = {nombre: self[nombre].value() or "" for nombre in ("formato_direccion", *CAMPOS_DIRECCION)}
        datos["formato_direccion"] = datos["formato_direccion"] or FormatoDireccion.NOMENCLATURA
        return datos

    def clean(self):
        datos = super().clean()
        for nombre in (*CAMPOS_VIA, *CAMPOS_LUGAR):
            if nombre in datos:
                datos[nombre] = " ".join(datos[nombre].split())
        sin_nomenclatura = datos.get("formato_direccion") == FormatoDireccion.SIN_NOMENCLATURA
        # Sin nomenclatura estos campos están ocultos y se vacían: no se validan (el error no se vería).
        for nombre in () if sin_nomenclatura else CAMPOS_NUMEROS:
            if nombre not in datos:
                continue
            datos[nombre] = datos[nombre].strip("#- ")  # el «#» y el «-» los pone la app
            escrito = SECTOR_ESCRITO.match(datos[nombre])
            if escrito:
                sector = escrito[2].upper()
                if datos.get(f"{nombre}_sector") not in ("", None, sector):
                    self.add_error(nombre, "Aquí dice Sur o Este distinto al del selector: deja solo uno.")
                    continue
                datos[nombre] = escrito[1].strip("#- ")
                datos[f"{nombre}_sector"] = sector

        if sin_nomenclatura:
            datos.update({nombre: "" for nombre in (*CAMPOS_VIA, *CAMPOS_SECTOR)})
        # El municipio viene escrito: solo no cuenta como dirección.
        escritos = [n for n in CAMPOS_DIRECCION if n != "municipio" and (datos.get(n) or n in self.errors)]
        if not escritos:
            datos.update({nombre: "" for nombre in ("formato_direccion", *CAMPOS_DIRECCION)})
            return datos

        if sin_nomenclatura:
            if not datos.get("barrio") and not datos.get("indicaciones"):
                self.add_error("barrio", "Escribe el barrio o vereda, o las indicaciones para llegar.")
            obligatorios = ("municipio",)
        else:
            datos["formato_direccion"] = FormatoDireccion.NOMENCLATURA
            obligatorios = (*CAMPOS_VIA, "municipio")
        for nombre in obligatorios:
            if not datos.get(nombre) and nombre not in self.errors:
                self.add_error(nombre, "Falta este dato de la dirección.")
        return datos


class ClienteForm(DireccionForm):
    class Meta(DireccionForm.Meta):
        fields = [
            "primer_nombre",
            "segundo_nombre",
            "primer_apellido",
            "segundo_apellido",
            "telefono",
            "nombre_negocio",
            *CAMPOS_FORM_DIRECCION,
        ]
        widgets = {
            **DireccionForm.Meta.widgets,
            "telefono": forms.TextInput(attrs={"placeholder": "300 000 0000", "inputmode": "tel"}),
            "nombre_negocio": forms.TextInput(attrs={"placeholder": "Ej.: Tienda La Esquina"}),
        }


class ClienteRapidoForm(DireccionForm):
    """Crear cliente desde el buscador, sin salir de lo que se está haciendo."""

    class Meta(DireccionForm.Meta):
        fields = ["primer_nombre", "primer_apellido", "telefono", "nombre_negocio", *CAMPOS_FORM_DIRECCION]
