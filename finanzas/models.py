"""Finanzas: proveedores, compras de insumos, nómina de producción, gastos y movimientos de caja (ver
README, sección Finanzas). Eliminar es borrado lógico: el registro queda en el historial."""

from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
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
    # Cuándo quedó pagada en la app (la hora que se muestra); fecha_pago es el día que se pagó.
    pago_registrado_en = models.DateTimeField("pago registrado en", null=True, blank=True, editable=False)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self.pagada:
            self.pago_registrado_en = None
        elif self.pago_registrado_en is None:
            self.pago_registrado_en = timezone.now()
        super().save(*args, **kwargs)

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
    # Abono (capital + interés) a un préstamo del empleado, escrito en este pago. db_default: la versión
    # anterior de la app puede seguir guardando pagos si hay que devolver el código.
    descuento_prestamo = models.PositiveIntegerField("abono a préstamo", default=0, db_default=0)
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
        """Lo que cuenta como nómina: el valor menos los anticipos descontados."""
        return self.valor - self.descuento_anticipos

    @property
    def entregado(self):
        """Lo que recibe el empleado. El abono a préstamo no baja la nómina: es capital e interés que devuelve."""
        return self.pagado - self.descuento_prestamo


class MovimientoCaja(Movimiento):
    """Plata que entra o sale y no es venta, compra, nómina ni gasto. El capital nunca es ingreso ni gasto."""

    class Tipo(models.TextChoices):
        APORTE = "APORTE", "Aporte del dueño"
        RETIRO = "RETIRO", "Retiro del dueño"
        INVERSION = "INVERSION", "Inversión"
        AHORRO = "AHORRO", "Ahorro"
        PRESTAMO_RECIBIDO = "PRESTAMO_RECIBIDO", "Préstamo recibido"
        PRESTAMO_OTORGADO = "PRESTAMO_OTORGADO", "Préstamo otorgado"

    class Medio(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        BANCO = "BANCO", "Banco"

    class Estado(models.TextChoices):
        ABIERTO = "ABIERTO", "Abierto"
        CERRADO = "CERRADO", "Cerrado"

    COLOCACIONES = (Tipo.INVERSION,)  # salen y vuelven, con rendimiento
    PRESTAMOS = (Tipo.PRESTAMO_RECIBIDO, Tipo.PRESTAMO_OTORGADO)
    CON_ESTADO = (*COLOCACIONES, *PRESTAMOS)
    ENTRADAS = (Tipo.APORTE, Tipo.PRESTAMO_RECIBIDO)

    tipo = models.CharField("tipo", max_length=17, choices=Tipo.choices)
    medio_pago = models.CharField("medio", max_length=13, choices=Medio.choices, default=Medio.EFECTIVO)
    # Con quién: un empleado (solo en préstamo otorgado) o un destino o tercero escrito.
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, null=True, blank=True, related_name="prestamos")
    persona = models.CharField("destino o persona", max_length=120, blank=True)
    # Solo préstamos. El calendario de cuotas se calcula (finanzas/caja.py), no se guarda.
    meses = models.PositiveSmallIntegerField(
        "a cuántos meses", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(120)]
    )
    interes_mensual = models.DecimalField(
        "interés mensual (%)", max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    primera_cuota = models.DateField("primera cuota", null=True, blank=True)
    estado = models.CharField("estado", max_length=7, choices=Estado.choices, blank=True)
    fecha_cierre = models.DateField("fecha de cierre", null=True, blank=True)
    perdida = models.PositiveIntegerField("pérdida", default=0)  # capital sin volver al cerrar
    motivo_cierre = models.CharField("motivo del cierre", max_length=200, blank=True)  # vacío: se cerró solo al pagarse
    history = HistoricalRecords(verbose_name="historial del movimiento")

    class Meta(Movimiento.Meta):
        verbose_name = "movimiento de caja"
        verbose_name_plural = "movimientos de caja"
        indexes = [models.Index(fields=["fecha"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(empleado__isnull=True) | models.Q(persona=""),
                name="movimiento_caja_empleado_o_persona",
            ),
            models.CheckConstraint(
                condition=~models.Q(estado="CERRADO") | models.Q(fecha_cierre__isnull=False),
                name="movimiento_caja_cerrado_con_fecha",
            ),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.con_quien}" if self.con_quien else self.get_tipo_display()

    @property
    def con_quien(self):
        return self.empleado.nombre_completo if self.empleado_id else self.persona

    @property
    def es_prestamo(self):
        return self.tipo in self.PRESTAMOS

    @property
    def es_colocacion(self):
        return self.tipo in self.COLOCACIONES

    @property
    def es_ahorro(self):
        """Un bolsillo: se le agrega y se le saca. No rinde, no se cierra y nunca cambia la ganancia."""
        return self.tipo == self.Tipo.AHORRO

    @property
    def tiene_estado(self):
        return self.tipo in self.CON_ESTADO

    @property
    def es_entrada(self):
        return self.tipo in self.ENTRADAS

    @property
    def cerrado(self):
        return self.estado == self.Estado.CERRADO


class AbonoCaja(Auditable):
    """Una devolución (inversión), un abono (préstamo) o un registro de un ahorro.

    Se separa en capital, extra y recuperado: `extra` es rendimiento o interés según el tipo del movimiento y
    `recuperado` es lo que llega después de haberlo cerrado como pérdida. En un ahorro, `agregado` es lo que
    entra al bolsillo y `capital` lo que se saca.
    """

    movimiento = models.ForeignKey(MovimientoCaja, on_delete=models.PROTECT, related_name="abonos")
    fecha = models.DateField("fecha")
    medio_pago = models.CharField("medio", max_length=13, choices=MovimientoCaja.Medio.choices, blank=True)
    capital = models.PositiveIntegerField("capital", default=0)
    extra = models.PositiveIntegerField("rendimiento o interés", default=0)
    recuperado = models.PositiveIntegerField("pérdida recuperada", default=0)
    agregado = models.PositiveIntegerField("agregado al ahorro", default=0)
    tras_cierre = models.BooleanField("recibido después del cierre", default=False)
    # Si salió de un pago de nómina: solo se cambia desde allí (y no tiene medio).
    pago_nomina = models.ForeignKey(PagoNomina, on_delete=models.PROTECT, null=True, blank=True, related_name="abonos")
    nota = models.CharField("nota", max_length=200, blank=True)
    activo = models.BooleanField("activo", default=True)
    history = HistoricalRecords(verbose_name="historial del abono")

    class Meta:
        verbose_name = "abono"
        verbose_name_plural = "abonos"
        ordering = ["fecha", "pk"]
        indexes = [models.Index(fields=["fecha"])]
        constraints = [
            models.UniqueConstraint(
                fields=["pago_nomina"], condition=models.Q(activo=True), name="abono_uno_por_pago_de_nomina"
            )
        ]

    def __str__(self):
        return f"{self.movimiento} · {self.total}"

    @property
    def total(self):
        return self.capital + self.extra + self.recuperado + self.agregado
