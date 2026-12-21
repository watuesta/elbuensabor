"""Reglas de Entregas: cerrar la cuenta del día de cada repartidor (02-reglas-de-negocio.md).

Devoluciones, ventas a crédito, comisión (pagar hoy o acumular), dinero recibido y su diferencia.
Las vistas solo llaman a estas funciones; los montos que valen se calculan aquí.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha1

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.utils import timezone

from core.formato import formato_cop
from personas.models import Empleado

from . import calculos
from .models import ComisionMovimiento, CuentaDia, Credito, Despacho, DespachoItem, Recepcion, Venta
from .servicios import CANTIDAD_MAXIMA, TOTAL_MAXIMO, _guardar

LARGO_DETALLE = 200


@dataclass
class Totales:
    entregado: int
    devuelto: int
    vendido: int
    creditos: int
    porcentaje: Decimal
    comision: int

    def dinero_a_recibir(self, modo):
        pagada_hoy = self.comision if modo == CuentaDia.ModoComision.PAGAR_HOY else 0
        return calculos.dinero_a_recibir(self.vendido, self.creditos, pagada_hoy)


def totales(cuenta):
    """Totales de la cuenta. Abierta: con lo registrado hasta ahora y el % actual. Recibida: la foto guardada."""
    if cuenta.recibida:
        return Totales(
            cuenta.total_entregado,
            cuenta.total_devuelto,
            cuenta.total_vendido,
            cuenta.total_creditos,
            cuenta.porcentaje_aplicado,
            cuenta.comision,
        )
    items = cuenta.despacho.items.all()
    entregado = sum(item.total for item in items)
    devuelto = sum(calculos.valor_linea(item.devuelto, item.precio_unitario) for item in items)
    vendido = calculos.vendido(entregado, devuelto)
    creditos = sum(credito.valor for credito in cuenta.creditos.all())
    porcentaje = cuenta.despacho.empleado.porcentaje_ganancia
    return Totales(entregado, devuelto, vendido, creditos, porcentaje, calculos.comision(vendido, porcentaje))


def pendientes():
    """Cuentas por recibir: despachos que ya salieron y cuya cuenta no se ha cerrado."""
    return CuentaDia.objects.filter(despacho__estado=Despacho.Estado.EN_REPARTO).exclude(estado=CuentaDia.Estado.RECIBIDA)


def sumas_libro(desde=None, hasta=None):
    """Sumas del libro de comisiones, para aggregate() o annotate(). El único lugar que las define.

    - de_cuentas: causada al cerrar cuentas en el periodo (por el día en que se cerró).
    - de_ventas: causada por ventas genéricas con fecha en el periodo (como sus ventas).
    - reversada: quitada en el periodo al anular ventas genéricas.
    - pagada: pagada en el periodo.  - saldo: lo que se le debe hoy (de todos los días).
    """
    tipo = ComisionMovimiento.Tipo
    sumas = {"saldo": Sum("valor", filter=Q(tipo=tipo.CAUSADA), default=0)
             - Sum("valor", filter=Q(tipo=tipo.REVERSADA), default=0)
             - Sum("valor", filter=Q(tipo=tipo.PAGADA), default=0)}
    if desde is not None:
        creado = Q(creado_en__date__range=(desde, hasta))
        sumas.update(
            de_cuentas=Sum("valor", filter=Q(tipo=tipo.CAUSADA, venta__isnull=True) & creado, default=0),
            de_ventas=Sum("valor", filter=Q(tipo=tipo.CAUSADA, venta__fecha__range=(desde, hasta)), default=0),
            reversada=Sum("valor", filter=Q(tipo=tipo.REVERSADA) & creado, default=0),
            pagada=Sum("valor", filter=Q(tipo=tipo.PAGADA) & creado, default=0),
        )
    return sumas


def saldo_comision(empleado):
    """Ganancia acumulada sin pagar del vendedor: Σ causadas − Σ reversadas − Σ pagadas."""
    return ComisionMovimiento.objects.filter(empleado=empleado).aggregate(**sumas_libro())["saldo"]


def version():
    """Huella de lo que muestra Entregas: cambia si algo se crea, edita o borra en despachos, cuentas,
    créditos, recepciones, ventas o comisiones. La página la compara cada 30 s para avisar de cambios."""
    partes = []
    for modelo in (Despacho, DespachoItem, CuentaDia, Credito, Recepcion, ComisionMovimiento, Venta):
        datos = modelo.objects.aggregate(n=Count("pk"), ultimo=Max("actualizado_en"))
        partes.append(f"{datos['n']}:{datos['ultimo'].isoformat() if datos['ultimo'] else '-'}")
    return sha1("|".join(partes).encode()).hexdigest()[:16]


# ───────── Lectura de lo que escribe el usuario ─────────


def leer_devuelto(texto):
    """Unidades devueltas: 0 o más, máximo dos decimales."""
    texto = str(texto if texto is not None else "").strip().replace(",", ".") or "0"
    try:
        cantidad = Decimal(texto)
    except InvalidOperation:
        raise ValidationError("Escribe las devoluciones con números.") from None
    if not cantidad.is_finite() or cantidad < 0:
        raise ValidationError("Las devoluciones no pueden ser negativas.")
    if cantidad > CANTIDAD_MAXIMA:
        raise ValidationError("Las devoluciones no pueden ser más de lo entregado.")
    if cantidad != cantidad.quantize(Decimal("0.01")):
        raise ValidationError("Usa máximo dos decimales en las devoluciones.")
    return cantidad


def leer_devueltos(datos):
    """{item_id: cantidad} desde los campos `devuelto_<id>` del formulario."""
    devueltos = {}
    for clave, valor in datos.items():
        if clave.startswith("devuelto_") and clave[9:].isdigit():
            devueltos[int(clave[9:])] = leer_devuelto(valor)
    return devueltos


def leer_pesos(texto, nombre="el monto"):
    limpio = str(texto or "").replace("$", "").replace(".", "").replace(" ", "").strip()
    if not limpio:
        raise ValidationError(f"Escribe {nombre}.")
    if not limpio.isdigit():
        raise ValidationError(f"Escribe {nombre} en pesos, sin decimales. Ej.: 44.640")
    valor = int(limpio)
    if valor > TOTAL_MAXIMO:
        raise ValidationError(f"{nombre.capitalize()} es demasiado grande.")
    return valor


# ───────── Paso 1: devoluciones ─────────


def _cuenta_bloqueada(cuenta_id):
    return CuentaDia.objects.select_for_update().select_related("despacho__empleado").get(pk=cuenta_id)


def _exigir_sin_recibir(cuenta):
    if cuenta.recibida:
        raise ValidationError(f"La cuenta del {cuenta.fecha:%d/%m/%Y} de {cuenta.empleado} ya se recibió: no se cambia.")


def _marcar_en_proceso(cuenta, usuario):
    if cuenta.estado == CuentaDia.Estado.PENDIENTE:
        cuenta.estado = CuentaDia.Estado.EN_PROCESO
        _guardar(cuenta, usuario)


@transaction.atomic
def guardar_devoluciones(cuenta, devueltos, usuario):
    """Guarda las unidades devueltas por producto (≤ entregadas). Devuelve cuántas líneas cambiaron."""
    cuenta = _cuenta_bloqueada(cuenta.pk)
    _exigir_sin_recibir(cuenta)
    items = {item.pk: item for item in cuenta.despacho.items.select_related("producto")}
    cambiados = 0
    for item_id, cantidad in devueltos.items():
        item = items.get(item_id)
        if item is None:
            raise ValidationError("Uno de los productos ya no está en este despacho. Recarga la página.")
        if cantidad > item.cantidad:
            raise ValidationError(
                f"{item.producto}: no se pueden devolver más de {item.cantidad.normalize():f} {item.producto.unidad_corta} (lo entregado)."
            )
        if cantidad != item.devuelto:
            item.devuelto = cantidad
            _guardar(item, usuario, "Devolución en Entregas")
            cambiados += 1
    if cambiados:
        _marcar_en_proceso(cuenta, usuario)
    return cambiados


# ───────── Paso 2: ventas a crédito ─────────


def _validar_credito(valor, fecha, detalle):
    if valor is None or valor <= 0:
        raise ValidationError("El valor de la deuda debe ser mayor que cero.")
    if valor > TOTAL_MAXIMO:
        raise ValidationError("El valor de la deuda es demasiado grande.")
    if fecha > timezone.localdate():
        raise ValidationError("La fecha del crédito no puede ser futura.")
    if len(detalle) > LARGO_DETALLE:
        raise ValidationError(f"El detalle puede tener máximo {LARGO_DETALLE} caracteres.")


@transaction.atomic
def agregar_credito(cuenta, cliente, valor, fecha, detalle, usuario):
    """Lo que un cliente quedó debiendo. Queda a nombre del cliente y del vendedor de la cuenta."""
    cuenta = _cuenta_bloqueada(cuenta.pk)
    _exigir_sin_recibir(cuenta)
    detalle = (detalle or "").strip()
    _validar_credito(valor, fecha, detalle)
    credito = Credito(cliente=cliente, vendedor=cuenta.empleado, cuenta=cuenta, valor=valor, fecha=fecha, detalle=detalle)
    _guardar(credito, usuario)
    _marcar_en_proceso(cuenta, usuario)
    return credito


@transaction.atomic
def editar_credito(credito, cliente, valor, fecha, detalle, usuario):
    cuenta = _cuenta_bloqueada(credito.cuenta_id)
    _exigir_sin_recibir(cuenta)
    credito = Credito.objects.select_for_update().get(pk=credito.pk)
    detalle = (detalle or "").strip()
    _validar_credito(valor, fecha, detalle)
    credito.cliente, credito.valor, credito.fecha, credito.detalle = cliente, valor, fecha, detalle
    return _guardar(credito, usuario)


@transaction.atomic
def quitar_credito(credito, usuario):
    cuenta = _cuenta_bloqueada(credito.cuenta_id)
    _exigir_sin_recibir(cuenta)
    credito._change_reason = f"Quitado por {usuario}"
    credito.delete()


@transaction.atomic
def cobrar_credito(credito, usuario):
    """El cliente pagó su deuda después: Gestión o Admin lo registran desde el día de la deuda."""
    credito = Credito.objects.select_for_update().select_related("cuenta").get(pk=credito.pk)
    if credito.pagado:
        raise ValidationError(f"El crédito de {credito.cliente} ya estaba pagado.")
    if not credito.cuenta.recibida:
        raise ValidationError("Primero recibe la cuenta de ese día. Mientras tanto el crédito se puede editar o quitar.")
    credito.pagado = True
    credito.pagado_en = timezone.now()
    credito.pagado_por = usuario
    return _guardar(credito, usuario, "Pago del cliente")


# ───────── Paso 3: cerrar la cuenta ─────────


@transaction.atomic
def recibir_cuentas(cuentas, modo, monto, medio, usuario, efectivo=0, transferencia=0):
    """Cierra una o varias cuentas del mismo vendedor con una sola recepción de dinero.

    Guarda en cada cuenta la foto de sus totales y del porcentaje aplicado, causa la comisión en el
    libro del vendedor y, si se paga hoy, registra también el pago.
    """
    if not cuentas:
        raise ValidationError("Elige al menos una cuenta para recibir.")
    if modo not in CuentaDia.ModoComision.values:
        raise ValidationError("Elige si la ganancia del vendedor se paga hoy o se acumula.")
    if medio not in Recepcion.Medio.values:
        raise ValidationError("Elige el medio de pago.")
    if medio == Recepcion.Medio.MIXTO:
        if efectivo + transferencia != monto:
            raise ValidationError("En pago mixto, efectivo + transferencia debe sumar el monto recibido.")
    else:
        efectivo = monto if medio == Recepcion.Medio.EFECTIVO else 0
        transferencia = monto if medio == Recepcion.Medio.TRANSFERENCIA else 0

    bloqueadas = list(
        CuentaDia.objects.select_for_update()
        .filter(pk__in=[c.pk for c in cuentas])
        .select_related("despacho__empleado")
        .order_by("despacho__fecha")
    )
    if len(bloqueadas) != len({c.pk for c in cuentas}):
        raise ValidationError("Una de las cuentas ya no existe. Recarga la página.")
    vendedores = {c.despacho.empleado_id for c in bloqueadas}
    if len(vendedores) > 1:
        raise ValidationError("Solo se reciben juntas cuentas del mismo vendedor.")
    for cuenta in bloqueadas:
        _exigir_sin_recibir(cuenta)
        if cuenta.despacho.estado != Despacho.Estado.EN_REPARTO:
            raise ValidationError(f"El despacho del {cuenta.fecha:%d/%m/%Y} todavía no ha salido.")

    vendedor = bloqueadas[0].despacho.empleado
    calculadas = [(cuenta, totales(cuenta)) for cuenta in bloqueadas]
    for cuenta, t in calculadas:
        if t.creditos > t.vendido:
            raise ValidationError(
                f"Cuenta del {cuenta.fecha:%d/%m/%Y}: los créditos ({formato_cop(t.creditos)}) superan lo vendido ({formato_cop(t.vendido)}). Revisa devoluciones y créditos."
            )
        if t.dinero_a_recibir(modo) < 0:
            # Créditos + ganancia superan lo vendido: con «Pagar hoy» habría que darle plata al vendedor.
            raise ValidationError(
                f"Cuenta del {cuenta.fecha:%d/%m/%Y}: con «Pagar hoy» el dinero a recibir queda en "
                f"{formato_cop(t.dinero_a_recibir(modo))}. Elige «Acumular» para pagarle la ganancia después."
            )
    esperado = sum(t.dinero_a_recibir(modo) for _, t in calculadas)

    recepcion = Recepcion(
        vendedor=vendedor,
        monto_recibido=monto,
        medio_pago=medio,
        monto_efectivo=efectivo,
        monto_transferencia=transferencia,
        dinero_esperado=esperado,
        diferencia=calculos.diferencia(monto, esperado),
    )
    _guardar(recepcion, usuario)

    for cuenta, t in calculadas:
        cuenta.estado = CuentaDia.Estado.RECIBIDA
        cuenta.porcentaje_aplicado = t.porcentaje
        cuenta.total_entregado = t.entregado
        cuenta.total_devuelto = t.devuelto
        cuenta.total_vendido = t.vendido
        cuenta.total_creditos = t.creditos
        cuenta.comision = t.comision
        cuenta.comision_modo = modo
        cuenta.dinero_esperado = t.dinero_a_recibir(modo)
        cuenta.recepcion = recepcion
        _guardar(cuenta, usuario, "Cuenta recibida")
        if t.comision:
            _guardar(ComisionMovimiento(empleado=vendedor, cuenta=cuenta, tipo=ComisionMovimiento.Tipo.CAUSADA, valor=t.comision), usuario)
            if modo == CuentaDia.ModoComision.PAGAR_HOY:
                _guardar(ComisionMovimiento(empleado=vendedor, cuenta=cuenta, tipo=ComisionMovimiento.Tipo.PAGADA, valor=t.comision), usuario)
    return recepcion


@transaction.atomic
def pagar_comision(empleado, valor, usuario):
    """Paga (todo o parte de) la ganancia acumulada del vendedor. Se hace en Entregas."""
    empleado = Empleado.objects.select_for_update().get(pk=empleado.pk)
    saldo = saldo_comision(empleado)
    if valor <= 0:
        raise ValidationError("El valor a pagar debe ser mayor que cero.")
    if valor > saldo:
        raise ValidationError(f"{empleado} tiene {formato_cop(saldo)} acumulados: no se puede pagar más.")
    return _guardar(ComisionMovimiento(empleado=empleado, tipo=ComisionMovimiento.Tipo.PAGADA, valor=valor), usuario)
