from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from simple_history.models import HistoricalRecords

from catalogo.models import Producto
from core.models import Auditable
from personas.models import Empleado


class Despacho(Auditable):
    """Lo que sale con un empleado en un día. Un solo despacho por empleado y día."""

    class Estado(models.TextChoices):
        ABIERTO = "ABIERTO", "Por despachar"
        EN_REPARTO = "EN_REPARTO", "En reparto"

    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="despachos")
    fecha = models.DateField("fecha")
    estado = models.CharField("estado", max_length=12, choices=Estado.choices, default=Estado.ABIERTO)
    despachado_en = models.DateTimeField("despachado en", null=True, blank=True)
    despachado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    history = HistoricalRecords(verbose_name="historial del despacho")

    class Meta:
        verbose_name = "despacho"
        verbose_name_plural = "despachos"
        ordering = ["-fecha", "empleado_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["empleado", "fecha"],
                name="despacho_unico_por_empleado_y_dia",
                violation_error_message="Ese empleado ya tiene un despacho ese día.",
            )
        ]
        indexes = [models.Index(fields=["fecha"])]

    def __str__(self):
        return f"{self.empleado} · {self.fecha:%Y-%m-%d}"

    @property
    def abierto(self):
        return self.estado == self.Estado.ABIERTO

    @property
    def total(self):
        return sum(item.total for item in self.items.all())


class DespachoItem(Auditable):
    class Origen(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        CALENDARIO = "CALENDARIO", "Calendario"

    despacho = models.ForeignKey(Despacho, on_delete=models.CASCADE, related_name="items")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="items_despacho")
    cantidad = models.DecimalField(
        "cantidad", max_digits=9, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    # Precio copiado del producto al registrar la línea: cambiar el costo no altera lo ya despachado.
    precio_unitario = models.PositiveIntegerField("precio unitario")
    total = models.PositiveIntegerField("total")
    origen = models.CharField("origen", max_length=12, choices=Origen.choices, default=Origen.MANUAL)
    history = HistoricalRecords(verbose_name="historial del ítem")

    class Meta:
        verbose_name = "ítem del despacho"
        verbose_name_plural = "ítems del despacho"
        ordering = ["pk"]

    def __str__(self):
        return f"{self.producto} × {self.cantidad}"
