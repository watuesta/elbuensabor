from django import forms

from core.campos import CampoCOP

from .models import Producto


class ProductoForm(forms.ModelForm):
    # En el formulario el costo es obligatorio (mockup 07); el modelo lo admite vacío por datos viejos.
    costo_unitario = CampoCOP(label="Costo unitario (COP)", widget=None)

    class Meta:
        model = Producto
        fields = ["nombre", "tipo", "costo_unitario"]
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": "Ej.: PAQUETE AREPA 300 X24", "autocomplete": "off"}),
            "tipo": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["costo_unitario"].widget.attrs["placeholder"] = "3.000"
        self.fields["tipo"].choices = Producto.Tipo.choices  # sin la opción vacía
        if self.instance.pk is None:
            self.fields["tipo"].initial = Producto.Tipo.AREPAS  # como en el mockup
