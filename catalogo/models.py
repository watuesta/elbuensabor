from django.db import models
from django.db.models.functions import Lower

from core.codigos import ConCodigo
from core.models import Auditable


class Producto(ConCodigo, Auditable):
    class Tipo(models.TextChoices):
        MASA = "MASA", "Masa"
        AREPAS = "AREPAS", "Arepas"

    class Unidad(models.TextChoices):
        KG = "KG", "KG"
        PAQUETE = "PAQUETE", "PAQUETE"

    # La unidad no se elige: sale del tipo.
    UNIDAD_POR_TIPO = {Tipo.MASA: Unidad.KG, Tipo.AREPAS: Unidad.PAQUETE}

    nombre = models.CharField("nombre del producto", max_length=120)
    tipo = models.CharField("tipo", max_length=10, choices=Tipo.choices)
    unidad = models.CharField("unidad de medida", max_length=10, choices=Unidad.choices, editable=False)
    # Puede quedar vacío en datos viejos; un producto sin costo genera una alerta en el Resumen.
    costo_unitario = models.PositiveIntegerField("costo unitario (COP)", null=True, blank=True)
    activo = models.BooleanField("activo", default=True)

    class Meta:
        verbose_name = "producto"
        verbose_name_plural = "productos"
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                Lower("nombre"),
                condition=models.Q(activo=True),
                name="producto_nombre_unico_activo",
                violation_error_message="Ya existe un producto con este nombre.",
            )
        ]

    def __str__(self):
        return self.nombre

    @property
    def unidad_corta(self):
        """Como se escribe junto a una cantidad: "50 und", "10 kg"."""
        return {self.Unidad.KG: "kg", self.Unidad.PAQUETE: "und"}[self.unidad]

    def clean(self):
        super().clean()
        self.nombre = " ".join((self.nombre or "").split()).upper()
        self.unidad = self.UNIDAD_POR_TIPO.get(self.tipo, self.unidad)

    def validate_constraints(self, exclude=None):
        # "activo" no está en el formulario y Django saltaría la restricción condicional.
        super().validate_constraints(exclude=set(exclude or ()) - {"activo"})

    def save(self, *args, **kwargs):
        self.unidad = self.UNIDAD_POR_TIPO[self.tipo]
        super().save(*args, **kwargs)
