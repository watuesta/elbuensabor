"""Reglas de los despachos. Las vistas solo llaman a estas funciones.

Cada función valida, guarda y deja auditoría (usuario, fecha y, al editar un despacho ya
despachado, el motivo en el historial).
"""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.utils import timezone

from catalogo.models import Producto
from core.permisos import puede

from .calculos import valor_linea
from .models import CreditoItem, CuentaDia, Despacho, DespachoItem, Pedido


CANTIDAD_MAXIMA = Decimal("100000")
TOTAL_MAXIMO = 2_000_000_000  # cabe en la columna del total (PositiveIntegerField)
LARGO_MOTIVO = 100  # history_change_reason de django-simple-history


def leer_cantidad(texto):
    """Cantidad escrita por el usuario ("10", "2,5", "2.5") como Decimal positivo."""
    try:
        cantidad = Decimal(str(texto).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise ValidationError("Escribe una cantidad válida.") from None
    if not cantidad.is_finite() or cantidad <= 0:
        raise ValidationError("La cantidad debe ser mayor que cero.")
    if cantidad > CANTIDAD_MAXIMA:
        raise ValidationError("La cantidad máxima por línea es 100.000.")
    if cantidad != cantidad.quantize(Decimal("0.01")):
        raise ValidationError("Usa máximo dos decimales en la cantidad.")
    return cantidad


def total_linea(cantidad, precio):
    total = valor_linea(cantidad, precio)
    if total > TOTAL_MAXIMO:
        raise ValidationError("El valor de la línea es demasiado grande. Revisa la cantidad.")
    return total


def precio_actual(producto):
    if producto.costo_unitario is None:
        raise ValidationError(f"{producto} no tiene costo. Pide a un Admin que lo registre en Productos.")
    return producto.costo_unitario


def _guardar(objeto, usuario, motivo=""):
    objeto.registrar_autor(usuario)
    if motivo:
        objeto._change_reason = motivo
    objeto.save()
    return objeto


def _exigir_no_calendario(item):
    if item.pedido_id:
        raise ValidationError(
            f"{item.producto} viene del pedido {item.codigo_pedido} del calendario y ya está asignado: no se cambia ni se quita."
        )


def exigir_repartidor(empleado):
    if not empleado.es_repartidor:
        raise ValidationError(f"{empleado} es de producción: solo los repartidores salen con despachos y pedidos.")


def _exigir_abierto(despacho):
    if not despacho.abierto:
        raise ValidationError("Este despacho ya salió. Para cambiarlo usa «Editar despacho».")


def exigir_permiso_si_reabierta(cuenta, usuario):
    """Una entrega reabierta solo la corrige quien puede reabrirla (Super admin)."""
    if cuenta.reabierta and not puede(usuario, "entregas", "reabrir"):
        raise ValidationError(
            f"La entrega de {cuenta.empleado} del {cuenta.fecha:%d/%m/%Y} está reabierta: solo el Super admin puede corregirla."
        )


def exigir_cuenta_sin_recibir(despacho, usuario, mensaje=None):
    """Bloquea la cuenta del día (si existe) hasta el fin de la transacción y exige que no esté recibida.

    Recibir la cuenta y guardar devoluciones también la bloquean: así un cambio al despacho no se
    cruza con el cierre. Devuelve la cuenta, si existe.
    """
    cuenta = CuentaDia.objects.select_for_update().filter(despacho=despacho).first()
    if cuenta and cuenta.recibida:
        raise ValidationError(
            mensaje
            or f"La cuenta de {despacho.empleado} del {despacho.fecha:%d/%m/%Y} ya se recibió en Entregas: ese despacho ya no se cambia."
        )
    if cuenta:
        exigir_permiso_si_reabierta(cuenta, usuario)
    return cuenta


def _despacho_del_dia_bloqueado(empleado, fecha, usuario):
    """El despacho del empleado ese día, creado si hace falta y bloqueado hasta el fin de la transacción.

    Si dos personas agregan el primer producto al mismo tiempo, una lo crea y la otra lo encuentra.
    """
    try:
        with transaction.atomic():
            Despacho.objects.get_or_create(empleado=empleado, fecha=fecha, defaults={"creado_por": usuario})
    except IntegrityError:
        pass  # lo creó otra petición en paralelo
    return Despacho.objects.select_for_update().get(empleado=empleado, fecha=fecha)


def _bloquear(despacho_id):
    return Despacho.objects.select_for_update().get(pk=despacho_id)


@transaction.atomic
def agregar_item(empleado, fecha, producto, cantidad, usuario, origen=DespachoItem.Origen.MANUAL, pedido=None):
    """Suma un producto al despacho del empleado en esa fecha (lo crea si no existe)."""
    exigir_repartidor(empleado)
    despacho = _despacho_del_dia_bloqueado(empleado, fecha, usuario)
    if origen == DespachoItem.Origen.MANUAL:
        _exigir_abierto(despacho)
    exigir_cuenta_sin_recibir(
        despacho,
        usuario,
        f"La cuenta del {fecha:%d/%m/%Y} de {empleado} se acaba de recibir en Entregas: vuelve a presionar «Asignar»."
        if pedido is not None
        else None,
    )
    precio = precio_actual(producto)
    item = DespachoItem(
        despacho=despacho,
        producto=producto,
        cantidad=cantidad,
        precio_unitario=precio,
        total=total_linea(cantidad, precio),
        origen=origen,
        pedido=pedido,
    )
    return _guardar(item, usuario)


@transaction.atomic
def cambiar_cantidad(item, cantidad, usuario):
    _exigir_abierto(_bloquear(item.despacho_id))
    _exigir_no_calendario(item)
    item.cantidad = cantidad
    item.total = total_linea(cantidad, item.precio_unitario)
    return _guardar(item, usuario)


@transaction.atomic
def quitar_item(item, usuario):
    _exigir_abierto(_bloquear(item.despacho_id))
    _exigir_no_calendario(item)
    item._change_reason = f"Quitado por {usuario}"
    item.delete()


@transaction.atomic
def despachar(despacho, usuario):
    """Marca todo como entregado: el despacho pasa a En reparto."""
    despacho = _bloquear(despacho.pk)
    _exigir_abierto(despacho)
    if not despacho.items.exists():
        raise ValidationError("Agrega al menos un producto antes de despachar.")
    despacho.estado = Despacho.Estado.EN_REPARTO
    despacho.despachado_en = timezone.now()
    despacho.despachado_por = usuario
    _guardar(despacho, usuario)
    # Su cuenta del día queda pendiente en Entregas.
    CuentaDia.objects.get_or_create(despacho=despacho, defaults={"creado_por": usuario})
    return despacho


@transaction.atomic
def editar_despacho(despacho, empleado, fecha, filas, motivo, usuario):
    """Popup «Editar despacho»: cambia empleado, fecha y productos, antes o después de despachar.

    `filas` es una lista de (item_id o None, producto, cantidad). Los ítems que no vengan se quitan.
    Un ítem que cambia de producto toma el precio actual; si solo cambia la cantidad, conserva su
    precio. El motivo (opcional) queda en el historial de cada cambio.
    """
    despacho = _bloquear(despacho.pk)
    if not filas:
        raise ValidationError("El despacho debe tener al menos un producto.")
    motivo = motivo.strip()
    if len(motivo) > LARGO_MOTIVO:
        raise ValidationError(f"El motivo puede tener máximo {LARGO_MOTIVO} caracteres.")
    motivo = motivo or "Editado"

    cuenta = exigir_cuenta_sin_recibir(despacho, usuario)
    if (despacho.empleado_id, despacho.fecha) != (empleado.pk, fecha):
        if cuenta and cuenta.reabierta:
            raise ValidationError("La entrega está reabierta: corrige productos y cantidades, pero no el repartidor ni la fecha.")
        exigir_repartidor(empleado)
        cuenta = CuentaDia.objects.filter(despacho=despacho).first()
        if cuenta and (
            cuenta.creditos.exists()
            or despacho.items.filter(devuelto__gt=0).exists()
            or cuenta.partes.filter(abono__anulado=False).exists()
        ):
            raise ValidationError(
                "La cuenta de este despacho ya tiene devoluciones, créditos o entregas parciales en Entregas: no se puede pasar a otro empleado ni a otro día."
            )

    actuales = {item.pk: item for item in despacho.items.select_related("producto")}
    # Lo que quedó en créditos por productos ya se vendió: no se puede bajar, cambiar ni quitar.
    en_credito = dict(
        CreditoItem.objects.filter(item__despacho=despacho).values("item").annotate(total=Sum("cantidad")).values_list("item", "total")
    )
    # Las líneas de pedidos del calendario ya entregados no se tocan: deben coincidir con el pedido.
    del_calendario = {pk: item for pk, item in actuales.items() if item.pedido_id}
    if del_calendario:
        enviadas = {item_id: (producto, cantidad) for item_id, producto, cantidad in filas if item_id}
        for pk, item in del_calendario.items():
            if enviadas.get(pk) != (item.producto, item.cantidad):
                _exigir_no_calendario(item)
        if (despacho.empleado_id, despacho.fecha) != (empleado.pk, fecha):
            raise ValidationError(
                "Este despacho tiene pedidos del calendario ya asignados a este empleado: no se puede pasar a otro empleado ni a otro día."
            )

    if (despacho.empleado_id, despacho.fecha) != (empleado.pk, fecha):
        despacho.empleado = empleado
        despacho.fecha = fecha
        try:
            with transaction.atomic():
                _guardar(despacho, usuario, motivo)
        except IntegrityError:
            raise ValidationError("Ese empleado ya tiene un despacho ese día.") from None

    conservados = set()
    for item_id, producto, cantidad in filas:
        item = actuales.get(item_id) if item_id else None
        if item_id and item is None:
            raise ValidationError("Uno de los productos ya no está en este despacho. Recarga la página.")
        if item is None:
            precio = precio_actual(producto)
            item = DespachoItem(despacho=despacho, producto=producto, precio_unitario=precio)
        elif item.producto_id != producto.pk:
            if item.pk in en_credito:
                raise ValidationError(f"{item.producto} está en un crédito: no se puede cambiar de producto.")
            if item.devuelto:
                raise ValidationError(f"{item.producto} ya tiene devoluciones en Entregas: no se puede cambiar de producto.")
            item.producto = producto
            item.precio_unitario = precio_actual(producto)
        else:
            conservados.add(item.pk)
            if item.cantidad == cantidad:
                continue
        if cantidad < item.devuelto + en_credito.get(item.pk, 0):
            if item.pk in en_credito:
                raise ValidationError(
                    f"{item.producto}: hay {en_credito[item.pk].normalize():f} en créditos y {item.devuelto.normalize():f} devueltos; la cantidad no puede ser menor."
                )
            raise ValidationError(
                f"{item.producto}: ya se registraron {item.devuelto.normalize():f} devueltos en Entregas; la cantidad no puede ser menor."
            )
        item.cantidad = cantidad
        item.total = total_linea(cantidad, item.precio_unitario)
        _guardar(item, usuario, motivo)
        conservados.add(item.pk)

    for item_id, item in actuales.items():
        if item_id not in conservados:
            if item.pk in en_credito:
                raise ValidationError(f"{item.producto} está en un crédito: no se puede quitar del despacho.")
            if item.devuelto:
                raise ValidationError(f"{item.producto} ya tiene devoluciones en Entregas: no se puede quitar del despacho.")
            item._change_reason = motivo
            item.delete()

    despacho.registrar_autor(usuario)
    despacho._change_reason = motivo
    despacho.save()
    return despacho


# ───────── Calendario de pedidos ─────────


class PedidoSinRepartidor(ValidationError):
    """Se intentó entregar un pedido que todavía no tiene repartidor."""


class CuentaDeHoyRecibida(ValidationError):
    """El repartidor ya cerró la cuenta de hoy: hay que confirmar a qué día se suma el pedido."""

    def __init__(self, pedido, dia):
        super().__init__(
            f"La cuenta de hoy de {pedido.empleado} ya se recibió: confirma que el pedido {pedido.codigo} "
            f"se suma a sus cuentas del {dia:%d/%m/%Y}."
        )
        self.dia = dia


def dia_para_asignar(empleado):
    """Hoy o, si esa cuenta ya se recibió, el primer día siguiente cuya cuenta no lo esté."""
    dia = timezone.localdate()
    recibidos = set(
        CuentaDia.objects.filter(
            despacho__empleado=empleado, despacho__fecha__gte=dia, estado=CuentaDia.Estado.RECIBIDA
        ).values_list("despacho__fecha", flat=True)
    )
    while dia in recibidos:
        dia += timedelta(days=1)
    return dia


def _pedido_bloqueado(pedido):
    # of=("self",): el repartidor puede ser nulo y PostgreSQL no bloquea el lado opcional de una unión.
    return Pedido.objects.select_for_update(of=("self",)).select_related("producto", "empleado").get(pk=pedido.pk)


@transaction.atomic
def entregar_al_empleado(pedido, usuario, dia_confirmado=None):
    """ACTIVO → ENTREGADO: suma el pedido a las cuentas de hoy del empleado.

    Si la cuenta de hoy ya se recibió, va a las del primer día siguiente sin recibir, pero solo si
    `dia_confirmado` es ese día: nunca se suma a un día que el usuario no vio. La fecha de entrega
    del pedido no cambia.

    Agrega un ítem con origen CALENDARIO al despacho de ese día (lo crea si no existe),
    aunque ese despacho ya haya salido. Ej.: Carlos tenía 50 paquetes + 10 kg; con el pedido #1
    (5 kg) quedó con 50 paquetes + 15 kg.
    """
    pedido = _pedido_bloqueado(pedido)
    if not pedido.activo:
        raise ValidationError(f"El pedido {pedido.codigo} está {pedido.get_estado_display().lower()}: ya no se puede asignar.")
    if pedido.empleado is None:
        raise PedidoSinRepartidor(f"El pedido {pedido.codigo} no tiene repartidor: elige uno antes de asignarlo.")
    dia = dia_para_asignar(pedido.empleado)
    if dia != timezone.localdate() and dia != dia_confirmado:
        raise CuentaDeHoyRecibida(pedido, dia)
    if dia_confirmado and dia != dia_confirmado:
        # La cuenta de hoy se reabrió con el popup abierto: ya no es el día que el usuario aceptó.
        raise ValidationError("Las cuentas del repartidor cambiaron: vuelve a presionar «Asignar».")
    item = agregar_item(
        pedido.empleado,
        dia,
        pedido.producto,
        pedido.cantidad,
        usuario,
        origen=DespachoItem.Origen.CALENDARIO,
        pedido=pedido,
    )
    pedido.estado = Pedido.Estado.ENTREGADO
    pedido.entregado_en = timezone.now()
    pedido.entregado_por = usuario
    _guardar(pedido, usuario)
    return item


@transaction.atomic
def cancelar_pedido(pedido, usuario):
    """ACTIVO → CANCELADO. Un pedido cancelado no se asigna a nadie y no tiene vuelta atrás."""
    pedido = _pedido_bloqueado(pedido)
    if not pedido.activo:
        raise ValidationError(f"El pedido {pedido.codigo} está {pedido.get_estado_display().lower()}: ya no se puede cancelar.")
    pedido.estado = Pedido.Estado.CANCELADO
    return _guardar(pedido, usuario)


def productos_frecuentes(limite=4):
    """Los productos más despachados en los últimos 60 días (chips de «Frecuentes»)."""
    desde = timezone.localdate() - timedelta(days=60)
    frecuentes = (
        Producto.objects.filter(activo=True, costo_unitario__isnull=False, items_despacho__despacho__fecha__gte=desde)
        .annotate(veces=Count("items_despacho"))
        .order_by("-veces", "pk")[:limite]
    )
    frecuentes = list(frecuentes)
    if len(frecuentes) < limite:
        ya = {p.pk for p in frecuentes}
        frecuentes += list(
            Producto.objects.filter(activo=True, costo_unitario__isnull=False).exclude(pk__in=ya)[: limite - len(frecuentes)]
        )
    return frecuentes
