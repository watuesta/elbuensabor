from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from simple_history.models import HistoricalRecords

from catalogo.models import Producto
from core.codigos import ConCodigo, codigo_de
from core.models import Auditable
from personas.models import Cliente, Empleado


class Pedido(ConCodigo, Auditable):
    """Pedido programado en el Calendario: un producto para entregar a un cliente en fecha y hora."""

    class Estado(models.TextChoices):
        ACTIVO = "ACTIVO", "Activo"
        ENTREGADO = "ENTREGADO", "Asignado"  # se le asignó al repartidor
        CANCELADO = "CANCELADO", "Cancelado"

    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="pedidos")
    cantidad = models.DecimalField(
        "cantidad", max_digits=9, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    fecha_entrega = models.DateField("fecha de entrega")
    hora_entrega = models.TimeField("hora de entrega")
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="pedidos")
    # Vacío = sin repartidor todavía: se puede programar así, pero no asignar (servicios.entregar_al_empleado).
    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="pedidos", null=True, blank=True)
    estado = models.CharField("estado", max_length=10, choices=Estado.choices, default=Estado.ACTIVO)
    entregado_en = models.DateTimeField("asignado al repartidor en", null=True, blank=True)
    entregado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    history = HistoricalRecords(verbose_name="historial del pedido")

    class Meta:
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"
        ordering = ["fecha_entrega", "hora_entrega", "pk"]
        indexes = [models.Index(fields=["fecha_entrega", "estado"])]

    def __str__(self):
        return f"{self.codigo} {self.producto} × {self.cantidad}"

    @property
    def activo(self):
        return self.estado == self.Estado.ACTIVO

    @property
    def valor(self):
        """Lo que vale el pedido: el valor despachado si ya se entregó; si no, cantidad × costo actual."""
        item = getattr(self, "item_despacho", None)
        if item is not None:
            return item.total
        if self.producto.costo_unitario is None:
            return None
        from .calculos import valor_linea

        return valor_linea(self.cantidad, self.producto.costo_unitario)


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

    @property
    def cuenta_recibida(self):
        """La cuenta del día si ya se recibió en Entregas (desde ahí el despacho no se cambia); si no, None."""
        cuenta = getattr(self, "cuenta", None)
        return cuenta if cuenta is not None and cuenta.recibida else None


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
    # Lo que el repartidor trajo de vuelta (Entregas, paso 1). Nunca más de lo entregado.
    devuelto = models.DecimalField("devuelto", max_digits=9, decimal_places=2, default=Decimal("0"))
    origen = models.CharField("origen", max_length=12, choices=Origen.choices, default=Origen.MANUAL)
    # Si vino del calendario («Asignar al repartidor»), el pedido que lo originó.
    pedido = models.OneToOneField(
        Pedido, on_delete=models.SET_NULL, null=True, blank=True, related_name="item_despacho"
    )
    history = HistoricalRecords(verbose_name="historial del ítem")

    class Meta:
        verbose_name = "ítem del despacho"
        verbose_name_plural = "ítems del despacho"
        ordering = ["pk"]

    @property
    def codigo_pedido(self):
        return codigo_de(Pedido, self.pedido_id)

    def __str__(self):
        return f"{self.producto} × {self.cantidad}"


class Recepcion(Auditable):
    """Dinero que entrega un repartidor al cerrar una o varias cuentas del día («Recibir los 3 días juntos»)."""

    class Medio(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"
        MIXTO = "MIXTO", "Mixto"

    vendedor = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="recepciones")
    monto_recibido = models.PositiveIntegerField("monto recibido")
    medio_pago = models.CharField("medio de pago", max_length=13, choices=Medio.choices)
    monto_efectivo = models.PositiveIntegerField("en efectivo", default=0)
    monto_transferencia = models.PositiveIntegerField("por transferencia", default=0)
    dinero_esperado = models.IntegerField("dinero a recibir")  # incluye los créditos anteriores que trajo
    diferencia = models.IntegerField("diferencia")  # recibido − esperado: positiva sobra, negativa falta
    # Créditos de días anteriores que el repartidor trajo cobrados en esta entrega (solo su valor, sin comisión).
    total_creditos_cobrados = models.PositiveIntegerField("créditos anteriores cobrados", default=0)
    # El Super admin la reabrió para corregirla: no cuenta como dinero recibido hasta que se reciba otra vez.
    # Sigue siendo la misma recepción, así que conserva su fecha original (creado_en).
    reabierta = models.BooleanField("reabierta", default=False)
    history = HistoricalRecords(verbose_name="historial de la recepción")

    class Meta:
        verbose_name = "recepción de cuentas"
        verbose_name_plural = "recepciones de cuentas"
        ordering = ["-creado_en"]

    @property
    def momento_del_pago(self):
        """La hora que muestran sus pagos: la de la última corrección, o la de recibida si nunca se reabrió.
        Solo es para mostrar: el dinero sigue contando en creado_en."""
        return self.actualizado_en if self.reaperturas.all() else self.creado_en

    def __str__(self):
        return f"{self.vendedor} · {self.monto_recibido}"


class Reapertura(Auditable):
    """Una entrega recibida que el Super admin reabrió para corregirla: por qué, quién, cuándo y qué decía antes."""

    recepcion = models.ForeignKey(Recepcion, on_delete=models.PROTECT, related_name="reaperturas")
    comentario = models.CharField("comentario", max_length=300)
    # Lo que se había recibido: monto, medio_pago, efectivo, transferencia, esperado, diferencia, modo,
    # creditos (ids de los anteriores que trajo cobrados) y cuentas (totales de cada día).
    antes = models.JSONField("valores anteriores")

    class Meta:
        verbose_name = "reapertura de entrega"
        verbose_name_plural = "reaperturas de entregas"
        ordering = ["creado_en", "pk"]

    def __str__(self):
        return f"{self.recepcion} · {self.comentario}"

    @property
    def medio_anterior(self):
        return Recepcion.Medio(self.antes["medio_pago"]).label


class CuentaDia(Auditable):
    """La cuenta de un repartidor por un día despachado (vista Entregas). Se crea al despachar."""

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        EN_PROCESO = "EN_PROCESO", "En proceso"
        RECIBIDA = "RECIBIDA", "Recibida"

    class ModoComision(models.TextChoices):
        PAGAR_HOY = "PAGAR_HOY", "Pagar hoy"
        ACUMULAR = "ACUMULAR", "Acumular"

    despacho = models.OneToOneField(Despacho, on_delete=models.PROTECT, related_name="cuenta")
    estado = models.CharField("estado", max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    # Foto al recibir la cuenta: cambiar después el porcentaje o los precios no altera lo cerrado.
    porcentaje_aplicado = models.DecimalField("porcentaje aplicado", max_digits=5, decimal_places=2, null=True, blank=True)
    total_entregado = models.PositiveIntegerField("total entregado", null=True, blank=True)
    total_devuelto = models.PositiveIntegerField("total devuelto", null=True, blank=True)
    total_vendido = models.PositiveIntegerField("total vendido", null=True, blank=True)
    total_creditos = models.PositiveIntegerField("ventas a crédito", null=True, blank=True)
    comision = models.PositiveIntegerField("ganancia del vendedor", null=True, blank=True)
    comision_modo = models.CharField("ganancia", max_length=9, choices=ModoComision.choices, blank=True)
    dinero_esperado = models.IntegerField("dinero a recibir", null=True, blank=True)
    recepcion = models.ForeignKey(Recepcion, on_delete=models.PROTECT, null=True, blank=True, related_name="cuentas")
    history = HistoricalRecords(verbose_name="historial de la cuenta")

    class Meta:
        verbose_name = "cuenta del día"
        verbose_name_plural = "cuentas del día"
        ordering = ["despacho__fecha", "pk"]
        indexes = [models.Index(fields=["estado"])]

    def __str__(self):
        return f"Cuenta {self.despacho}"

    @property
    def recibida(self):
        return self.estado == self.Estado.RECIBIDA

    @property
    def abonado(self):
        """Lo que ya entregó en entregas parciales vigentes. En listas, traer `partes__abono` de una vez."""
        return sum(parte.valor for parte in self.partes.all() if not parte.abono.anulado)

    @property
    def reabierta(self):
        """Ya se había recibido y el Super admin la reabrió: conserva su recepción y el porcentaje aplicado."""
        return not self.recibida and self.recepcion_id is not None

    @property
    def empleado(self):
        return self.despacho.empleado

    @property
    def fecha(self):
        return self.despacho.fecha


class Abono(Auditable):
    """Entrega parcial: dinero que el repartidor adelanta de cuentas que siguen abiertas.

    Cuenta como recibido el día en que se registra. Al recibir la cuenta solo se recibe lo que falta.
    No se borra: se anula, con su motivo.
    """

    vendedor = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="abonos")
    valor = models.PositiveIntegerField("valor")
    medio_pago = models.CharField("medio de pago", max_length=13, choices=Recepcion.Medio.choices)
    monto_efectivo = models.PositiveIntegerField("en efectivo", default=0)
    monto_transferencia = models.PositiveIntegerField("por transferencia", default=0)
    anulado = models.BooleanField("anulada", default=False)
    anulado_en = models.DateTimeField("anulada en", null=True, blank=True)
    anulado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    motivo_anulacion = models.CharField("motivo de la anulación", max_length=100, blank=True)
    history = HistoricalRecords(verbose_name="historial de la entrega parcial")

    class Meta:
        verbose_name = "entrega parcial"
        verbose_name_plural = "entregas parciales"
        ordering = ["creado_en", "pk"]

    def __str__(self):
        return f"{self.vendedor} · {self.valor}"


class AbonoDia(models.Model):
    """Qué parte de una entrega parcial cubre cada cuenta del día."""

    abono = models.ForeignKey(Abono, on_delete=models.CASCADE, related_name="partes")
    cuenta = models.ForeignKey(CuentaDia, on_delete=models.PROTECT, related_name="partes")
    valor = models.PositiveIntegerField("valor")

    class Meta:
        verbose_name = "día de la entrega parcial"
        verbose_name_plural = "días de las entregas parciales"

    def __str__(self):
        return f"{self.cuenta} · {self.valor}"


class Credito(Auditable):
    """Venta a crédito: lo que un cliente quedó debiendo. Queda a nombre del cliente y del vendedor.

    Cuenta como vendido (la comisión se calcula sobre todo lo vendido) pero no llega en el dinero
    del día. Se puede registrar desde En reparto antes de la entrega. Cuando el cliente paga
    (antes o después de la entrega), Gestión o Admin lo marcan cobrado con su medio de pago: el
    vendedor tampoco entrega ese valor, porque el dinero lo recibió el negocio.
    """

    class Medio(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"

    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="creditos")
    vendedor = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="creditos")
    cuenta = models.ForeignKey(CuentaDia, on_delete=models.PROTECT, related_name="creditos")
    valor = models.PositiveIntegerField("valor de la deuda")
    fecha = models.DateField("fecha")
    detalle = models.CharField("detalle", max_length=200, blank=True)
    pagado = models.BooleanField("pagado", default=False)
    pagado_en = models.DateTimeField("pagado en", null=True, blank=True)
    pagado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    medio_pago = models.CharField("medio del cobro", max_length=13, choices=Medio.choices, blank=True)
    # Si el repartidor trajo el pago al entregar otra cuenta: en qué entrega se cobró.
    cobrado_en = models.ForeignKey(
        "Recepcion", on_delete=models.PROTECT, null=True, blank=True, related_name="creditos_cobrados", verbose_name="cobrado en la entrega"
    )
    history = HistoricalRecords(verbose_name="historial del crédito")

    class Meta:
        verbose_name = "crédito"
        verbose_name_plural = "créditos"
        ordering = ["fecha", "pk"]
        indexes = [models.Index(fields=["pagado", "cliente"])]

    def __str__(self):
        return f"{self.cliente} · {self.valor}"

    @property
    def descripcion(self):
        """Qué quedó debiendo: los productos (si es por productos) y el detalle escrito."""
        partes = [str(linea) for linea in self.items.all()]
        if self.detalle:
            partes.append(self.detalle)
        return " · ".join(partes)

    @property
    def cobrado_antes_de_entregar(self):
        """El negocio lo cobró antes de recibir la cuenta del vendedor (solo trazabilidad)."""
        recepcion = self.cuenta.recepcion  # una cuenta reabierta conserva la suya
        return self.pagado and (recepcion is None or self.pagado_en < recepcion.creado_en)

    @property
    def momento_del_cobro(self):
        """Cuándo se muestra cobrado: si lo trajo el repartidor, con la hora de esa entrega (o de su corrección)."""
        return self.cobrado_en.momento_del_pago if self.cobrado_en else self.pagado_en


class CreditoItem(models.Model):
    """Producto del despacho que el cliente quedó debiendo («de este pedido quedó debiendo…»).

    Un crédito por productos suma sus líneas; uno por monto no tiene líneas. Lo acreditado de un
    producto no se puede devolver ni quitar del despacho (ya se vendió).
    """

    credito = models.ForeignKey(Credito, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(DespachoItem, on_delete=models.PROTECT, related_name="en_credito")
    cantidad = models.DecimalField("cantidad", max_digits=9, decimal_places=2)
    precio_unitario = models.PositiveIntegerField("precio unitario")
    valor = models.PositiveIntegerField("valor")
    history = HistoricalRecords(verbose_name="historial del producto en crédito")

    class Meta:
        verbose_name = "producto en crédito"
        verbose_name_plural = "productos en crédito"
        ordering = ["pk"]

    def __str__(self):
        return f"{self.cantidad.normalize():f} {self.item.producto.unidad_corta} {self.item.producto}"


class Venta(ConCodigo, Auditable):
    """Venta genérica de contado, por fuera de un despacho («venta extra»).

    La registran Super admin, Admin o Gestión. Si la hizo un repartidor, su porcentaje (congelado
    aquí) se suma a su ganancia acumulada; sin vendedor es una venta directa del negocio.
    """

    class Medio(models.TextChoices):
        EFECTIVO = "EFECTIVO", "Efectivo"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"

    fecha = models.DateField("fecha")
    vendedor = models.ForeignKey(
        Empleado, on_delete=models.PROTECT, null=True, blank=True, related_name="ventas", verbose_name="vendedor"
    )
    cliente = models.ForeignKey(
        Cliente, on_delete=models.PROTECT, null=True, blank=True, related_name="ventas", verbose_name="cliente"
    )
    medio_pago = models.CharField("medio de pago", max_length=13, choices=Medio.choices)
    total = models.PositiveIntegerField("total")
    porcentaje_aplicado = models.DecimalField("porcentaje aplicado", max_digits=5, decimal_places=2, null=True, blank=True)
    comision = models.PositiveIntegerField("ganancia del vendedor", default=0)
    nota = models.CharField("nota", max_length=200, blank=True)
    # Anular = borrado lógico: deja de contar en ventas y en la ganancia, pero queda el registro.
    activo = models.BooleanField("activa", default=True)
    anulada_en = models.DateTimeField("anulada en", null=True, blank=True)
    anulada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    motivo_anulacion = models.CharField("motivo de la anulación", max_length=100, blank=True)
    history = HistoricalRecords(verbose_name="historial de la venta")

    class Meta:
        verbose_name = "venta"
        verbose_name_plural = "ventas"
        ordering = ["-fecha", "-pk"]
        indexes = [models.Index(fields=["fecha", "activo"])]

    def __str__(self):
        return f"Venta {self.codigo} · {self.total}"


class VentaItem(models.Model):
    venta = models.ForeignKey(Venta, on_delete=models.CASCADE, related_name="items")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="items_venta")
    cantidad = models.DecimalField(
        "cantidad", max_digits=9, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    # Precio copiado del producto al vender, como en los despachos.
    precio_unitario = models.PositiveIntegerField("precio unitario")
    total = models.PositiveIntegerField("total")

    class Meta:
        verbose_name = "ítem de la venta"
        verbose_name_plural = "ítems de la venta"
        ordering = ["pk"]

    def __str__(self):
        return f"{self.producto} × {self.cantidad}"


class ComisionMovimiento(Auditable):
    """Libro de la ganancia del vendedor. Saldo por pagar = Σ causadas − Σ reversadas − Σ pagadas.

    Nunca se borra un movimiento: anular una venta genérica agrega uno REVERSADA, así los periodos
    ya cerrados conservan sus números. La ganancia de una entrega reabierta deja de contar hasta que se
    reciba otra vez (entregas.sumas_libro); entonces se corrige en su mismo movimiento, con su fecha.
    """

    class Tipo(models.TextChoices):
        CAUSADA = "CAUSADA", "Causada"
        REVERSADA = "REVERSADA", "Reversada"  # al anular la venta genérica que la causó
        PAGADA = "PAGADA", "Pagada"

    empleado = models.ForeignKey(Empleado, on_delete=models.PROTECT, related_name="comisiones")
    cuenta = models.ForeignKey(CuentaDia, on_delete=models.PROTECT, null=True, blank=True, related_name="comisiones")
    # Ganancia de una venta genérica (no sale de una cuenta del día).
    venta = models.ForeignKey(Venta, on_delete=models.PROTECT, null=True, blank=True, related_name="comisiones")
    tipo = models.CharField("tipo", max_length=9, choices=Tipo.choices)
    valor = models.PositiveIntegerField("valor")

    class Meta:
        verbose_name = "movimiento de comisión"
        verbose_name_plural = "movimientos de comisión"
        ordering = ["creado_en", "pk"]

    def __str__(self):
        return f"{self.empleado} · {self.get_tipo_display()} {self.valor}"
