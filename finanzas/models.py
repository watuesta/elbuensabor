"""Finanzas: proveedores, compras de insumos, nómina de producción y gastos (propuesta aprobada en
docs/diseno/propuestas/finanzas). Eliminar es borrado lógico: el registro queda en el historial."""

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from simple_history.models import HistoricalRecords

from core.codigos import ConCodigo
from core.models import Auditable
from personas.models import Empleado


class Proveedor(ConCodigo, Auditable):
    nombre = models.CharField("nombre del proveedor", max_length=120)
    telefono = models.CharField("teléfono", max_length=20, blank=True)
    nota = models.CharField("qué vende", max_length=200, blank=True)
    activo = models.BooleanField("activo", default=True)

    class Meta:
        verbose_name = "proveedor"
        verbose_name_plural = "proveedores"
        ordering = ["nombre"]
        constraints = [
            models.UniqueConstraint(
                Lower("nombre"),
                condition=models.Q(activo=True),
                name="proveedor_nombre_unico_activo",
                violation_error_message="Ya existe un proveedor con este nombre.",
            )
        ]

    def __str__(self):
        return self.nombre

    @property
    def iniciales(self):
        return "".join(p[0] for p in self.nombre.split()[:2]).upper()

    def clean(self):
        super().clean()
        self.nombre = " ".join((self.nombre or "").split())

    def validate_constraints(self, exclude=None):
        # "activo" no está en el formulario y Django saltaría la restricción condicional.
        super().validate_constraints(exclude=set(exclude or ()) - {"activo"})


class Movimiento(ConCodigo, Auditable):
    """Salida de dinero del negocio: fecha, valor, medio de pago y nota."""

    class Medio(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"

    fecha = models.DateField("fecha")
    valor = models.PositiveIntegerField("valor (COP)", validators=[MinValueValidator(1)])
    # Vacío solo en una factura por pagar (Compras y Gastos): el medio se registra al pagarla.
    medio_pago = models.CharField("medio de pago", max_length=13, choices=Medio.choices, default=Medio.EFECTIVO, blank=True)
    nota = models.CharField("nota", max_length=200, blank=True)
    activo = models.BooleanField("activo", default=True)

    class Meta:
        abstract = True
        ordering = ["-fecha", "-pk"]


class Factura(models.Model):
    """Compras y gastos pueden quedar por pagar (p. ej. la factura del maíz que se paga días después).

    Solo pago total. Cuentan en la utilidad desde la fecha de la factura; la deuda se ve aparte.
    """

    PAGADA, POR_PAGAR, VENCIDA = "PAGADA", "POR_PAGAR", "VENCIDA"

    pagada = models.BooleanField("pagada", default=True)
    fecha_limite = models.DateField("fecha límite de pago", null=True, blank=True)
    fecha_pago = models.DateField("fecha del pago", null=True, blank=True)

    class Meta:
        abstract = True

    def dias_para_vencer(self, hoy=None):
        """Días que faltan hasta la fecha límite (negativo si ya venció); None si no tiene o ya se pagó."""
        if self.pagada or self.fecha_limite is None:
            return None
        return (self.fecha_limite - (hoy or timezone.localdate())).days

    @property
    def estado_pago(self):
        if self.pagada:
            return self.PAGADA
        dias = self.dias_para_vencer()
        return self.VENCIDA if dias is not None and dias < 0 else self.POR_PAGAR

    @property
    def texto_vencimiento(self):
        """«Vence hoy», «Faltan 5 días», «Vencida hace 2 días» o «Sin fecha límite»."""
        dias = self.dias_para_vencer()
        if dias is None:
            return "" if self.pagada else "Sin fecha límite"
        if dias < 0:
            return f"Vencida hace {-dias} día{'s' if dias < -1 else ''}"
        if dias == 0:
            return "Vence hoy"
        if dias == 1:
            return "Vence mañana"
        return f"Faltan {dias} días"


class Compra(Factura, Movimiento):
    """Compra de insumos para producir (maíz, sal, empaques…)."""

    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="compras")
    detalle = models.CharField("qué se compró", max_length=200)
    history = HistoricalRecords(verbose_name="historial de la compra")

    class Meta(Movimiento.Meta):
        verbose_name = "compra"
        verbose_name_plural = "compras"
        indexes = [models.Index(fields=["fecha"])]

    def __str__(self):
        return f"{self.proveedor} · {self.detalle}"


class Gasto(Factura, Movimiento):
    class Categoria(models.TextChoices):
        SERVICIOS = "SERVICIOS", "Servicios públicos"
        ARRIENDO = "ARRIENDO", "Arriendo"
        TRANSPORTE = "TRANSPORTE", "Transporte"
        MANTENIMIENTO = "MANTENIMIENTO", "Mantenimiento"
        COMBUSTIBLE = "COMBUSTIBLE", "Combustible"
        OTRO = "OTRO", "Otro"

    categoria = models.CharField("categoría", max_length=13, choices=Categoria.choices)
    detalle = models.CharField("detalle", max_length=200)
    history = HistoricalRecords(verbose_name="historial del gasto")

    class Meta(Movimiento.Meta):
        verbose_name = "gasto"
        verbose_name_plural = "gastos"
        indexes = [models.Index(fields=["fecha"])]

    def __str__(self):
        return f"{self.get_categoria_display()} · {self.detalle}"


class PagoNomina(Movimiento):
    """Pago a un empleado de producción. Un anticipo se descuenta del siguiente pago (no anticipo)."""

    class Concepto(models.TextChoices):
        SALARIO = "SALARIO", "Salario"
        HORAS_EXTRA = "HORAS_EXTRA", "Horas extra"
        BONIFICACION = "BONIFICACION", "Bonificación"
        ANTICIPO = "ANTICIPO", "Anticipo"
        OTRO = "OTRO", "Otro"

    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="pagos_nomina")
    concepto = models.CharField("concepto", max_length=12, choices=Concepto.choices, default=Concepto.SALARIO)
    periodo_desde = models.DateField("periodo desde", null=True, blank=True)
    periodo_hasta = models.DateField("periodo hasta", null=True, blank=True)
    # Anticipos pendientes que se descontaron de este pago (lo calcula el servidor al guardar).
    descuento_anticipos = models.PositiveIntegerField("anticipos descontados", default=0)
    history = HistoricalRecords(verbose_name="historial del pago")

    class Meta(Movimiento.Meta):
        verbose_name = "pago de nómina"
        verbose_name_plural = "pagos de nómina"
        indexes = [models.Index(fields=["fecha"])]

    def __str__(self):
        return f"{self.empleado} · {self.get_concepto_display()}"

    @property
    def es_anticipo(self):
        return self.concepto == self.Concepto.ANTICIPO

    @property
    def pagado(self):
        """Lo que salió de caja: el valor menos los anticipos descontados."""
        return self.valor - self.descuento_anticipos
