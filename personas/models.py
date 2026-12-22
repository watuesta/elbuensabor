from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.codigos import ConCodigo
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
    def nombre_pila(self):
        """Solo los nombres, sin apellidos: «Juan Carlos»."""
        return " ".join(filter(None, [self.primer_nombre, self.segundo_nombre]))

    @property
    def iniciales(self):
        palabras = self.nombre_completo.split()
        return "".join(p[0] for p in palabras[:2]).upper()

    def clean(self):
        super().clean()
        for campo in self.CAMPOS_NOMBRE:
            setattr(self, campo, " ".join((getattr(self, campo) or "").split()))


class Empleado(ConCodigo, Persona):
    class Tipo(models.TextChoices):
        # Los repartidores salen con despachos y ganan comisión (se les paga en Entregas).
        # Los de producción trabajan en la fábrica y se les paga por Nómina.
        REPARTIDOR = "REPARTIDOR", "Repartidor"
        PRODUCCION = "PRODUCCION", "Producción"

    # Apodo de cariño («Memín»): opcional, se busca igual que el nombre y se muestra como pastilla.
    apodo = models.CharField("apodo", max_length=40, blank=True)
    tipo = models.CharField("tipo de empleado", max_length=10, choices=Tipo.choices, default=Tipo.REPARTIDOR)
    celular = models.CharField("celular", max_length=20)
    fecha_nacimiento = models.DateField("fecha de nacimiento", null=True, blank=True)
    # Comisión del repartidor (los de producción quedan en 0). Al crear el empleado lo escribe quien
    # lo registra; después solo Admin y Super admin lo cambian. Cada cuenta guarda el porcentaje que se le aplicó,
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

    @property
    def es_repartidor(self):
        return self.tipo == self.Tipo.REPARTIDOR

    @property
    def nombre_con_apodo(self):
        """Para textos planos (reportes, alertas): «Carlos Rodríguez (Memín)»."""
        return f"{self.nombre_completo} ({self.apodo})" if self.apodo else self.nombre_completo

    def clean(self):
        super().clean()
        self.apodo = " ".join((self.apodo or "").split())


class Cliente(ConCodigo, Persona):
    telefono = models.CharField("número de teléfono", max_length=20, blank=True)
    nombre_negocio = models.CharField("nombre del negocio", max_length=120, blank=True)
    direccion_negocio = models.CharField("dirección del negocio", max_length=200, blank=True)

    class Meta:
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering = ["pk"]
