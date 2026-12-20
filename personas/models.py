from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.models import Auditable


class Persona(Auditable):
    """Nombres al estilo colombiano: dos nombres y dos apellidos, los segundos opcionales."""

    primer_nombre = models.CharField("primer nombre", max_length=60)
    segundo_nombre = models.CharField("segundo nombre", max_length=60, blank=True)
    primer_apellido = models.CharField("primer apellido", max_length=60)
    segundo_apellido = models.CharField("segundo apellido", max_length=60, blank=True)
    activo = models.BooleanField("activo", default=True)

    CAMPOS_NOMBRE = ("primer_nombre", "segundo_nombre", "primer_apellido", "segundo_apellido")

    class Meta:
        abstract = True

    def __str__(self):
        return self.nombre_completo

    @property
    def nombre_completo(self):
        return " ".join(getattr(self, campo) for campo in self.CAMPOS_NOMBRE if getattr(self, campo))

    @property
    def iniciales(self):
        palabras = self.nombre_completo.split()
        return "".join(p[0] for p in palabras[:2]).upper()

    def clean(self):
        super().clean()
        for campo in self.CAMPOS_NOMBRE:
            setattr(self, campo, " ".join((getattr(self, campo) or "").split()))


class Empleado(Persona):
    celular = models.CharField("celular", max_length=20)
    fecha_nacimiento = models.DateField("fecha de nacimiento", null=True, blank=True)
    # Solo Admin y Super admin lo cambian. Cada cuenta guarda el porcentaje que se le aplicó,
    # así que cambiarlo no recalcula comisiones pasadas.
    porcentaje_ganancia = models.DecimalField(
        "porcentaje de ganancia",
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )

    class Meta:
        verbose_name = "empleado"
        verbose_name_plural = "empleados"
        ordering = ["pk"]


class Cliente(Persona):
    telefono = models.CharField("número de teléfono", max_length=20, blank=True)
    nombre_negocio = models.CharField("nombre del negocio", max_length=120, blank=True)
    direccion_negocio = models.CharField("dirección del negocio", max_length=200, blank=True)

    class Meta:
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering = ["pk"]
