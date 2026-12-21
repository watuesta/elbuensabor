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
from .models import ComisionMovimiento, CuentaDia, Credito, CreditoItem, Despacho, DespachoItem, Recepcion, Venta
from .servicios import CANTIDAD_MAXIMA, TOTAL_MAXIMO, _guardar, total_linea

LARGO_DETALLE = 200


@dataclass
class Totales:
    entregado: int
    devuelto: int
    vendido: int
    creditos: int
    porcentaje: Decimal
    comision: int

    @property
    def cobrado(self):
        return calculos.cobrado(self.vendido, self.creditos)

    def pagada_hoy(self, modo):
        """Parte de la ganancia que se queda hoy de lo cobrado (0 si se acumula)."""
        if modo != CuentaDia.ModoComision.PAGAR_HOY:
            return 0
        return calculos.ganancia_pagada_hoy(self.comision, self.cobrado)

    def acumulada(self, modo):
        """Parte de la ganancia que queda en su saldo para pagarle después."""
        return self.comision - self.pagada_hoy(modo)

    def dinero_a_recibir(self, modo):
        return calculos.dinero_a_recibir(self.vendido, self.creditos, self.pagada_hoy(modo))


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
def guardar_devoluciones(cuenta, devueltos, usuario, sin_credito=None):
    """Guarda las unidades devueltas por producto (≤ entregadas). Devuelve cuántas líneas cambiaron.

    `sin_credito`: crédito que se está editando en la misma transacción; sus líneas viejas no
    cuentan aquí (las nuevas se validan después contra estas devoluciones).
    """
    cuenta = _cuenta_bloqueada(cuenta.pk)
    _exigir_sin_recibir(cuenta)
    items = {item.pk: item for item in cuenta.despacho.items.select_related("producto")}
    en_credito = acreditados(cuenta.despacho, sin_credito)
    cambiados = 0
    for item_id, cantidad in devueltos.items():
        item = items.get(item_id)
        if item is None:
            raise ValidationError("Uno de los productos ya no está en este despacho. Recarga la página.")
        if cantidad > item.cantidad:
            raise ValidationError(
                f"{item.producto}: no se pueden devolver más de {item.cantidad.normalize():f} {item.producto.unidad_corta} (lo entregado)."
            )
        if cantidad > item.cantidad - en_credito.get(item.pk, 0):
            raise ValidationError(
                f"{item.producto}: {_cant(en_credito[item.pk])} {item.producto.unidad_corta} quedaron en crédito; "
                f"se pueden devolver máximo {_cant(item.cantidad - en_credito[item.pk])}."
            )
        if cantidad != item.devuelto:
            item.devuelto = cantidad
            _guardar(item, usuario, "Devolución en Entregas")
            cambiados += 1
    if cambiados:
        _marcar_en_proceso(cuenta, usuario)
    return cambiados


# ───────── Paso 2: ventas a crédito ─────────


def _cant(valor):
    return f"{Decimal(valor).normalize():f}".replace(".", ",")


def acreditados(despacho, sin_credito=None):
    """{item_id: cantidad} de cada producto del despacho que ya quedó en algún crédito."""
    filas = (
        CreditoItem.objects.filter(item__despacho=despacho)
        .exclude(credito_id=sin_credito)
        .values("item")
        .annotate(total=Sum("cantidad"))
        .values_list("item", "total")
    )
    return dict(filas)


def disponibles(cuenta, sin_credito=None, devueltos=None):
    """[(item, cantidad)] de lo despachado que todavía se puede dejar en crédito.

    Disponible = entregado − devuelto − lo que ya está en otros créditos de la cuenta.
    `devueltos` ({item_id: cantidad}): devoluciones escritas en Entregas que aún no se guardan.
    """
    en_credito = acreditados(cuenta.despacho, sin_credito)
    devueltos = devueltos or {}
    return [
        (item, max(item.cantidad - devueltos.get(item.pk, item.devuelto) - en_credito.get(item.pk, 0), Decimal("0")))
        for item in cuenta.despacho.items.select_related("producto")
    ]


def _armar_lineas(cuenta, lineas, sin_credito=None):
    """{item_id: cantidad} -> [(item, cantidad, valor)], validado contra lo disponible."""
    disponible = {item.pk: (item, cantidad) for item, cantidad in disponibles(cuenta, sin_credito)}
    armadas = []
    for item_id, cantidad in lineas.items():
        if not cantidad:
            continue
        if item_id not in disponible:
            raise ValidationError("Uno de los productos ya no está en este despacho. Recarga la página.")
        item, maximo = disponible[item_id]
        if cantidad < 0 or cantidad > maximo:
            raise ValidationError(
                f"{item.producto}: se pueden dejar en crédito máximo {_cant(maximo)} {item.producto.unidad_corta} "
                "(lo despachado menos devoluciones y otros créditos)."
            )
        armadas.append((item, cantidad, total_linea(cantidad, item.precio_unitario)))
    if not armadas:
        raise ValidationError("Elige al menos un producto con su cantidad, o escribe un valor.")
    return armadas


def _guardar_lineas(credito, armadas, usuario):
    """Deja en el crédito solo estas líneas; cada alta, cambio o baja queda en el historial."""
    actuales = {linea.item_id: linea for linea in credito.items.all()}
    for item, cantidad, valor in armadas:
        linea = actuales.pop(item.pk, None)
        if linea and (linea.cantidad, linea.valor) == (cantidad, valor):
            continue
        linea = linea or CreditoItem(credito=credito, item=item)
        linea.cantidad, linea.precio_unitario, linea.valor = cantidad, item.precio_unitario, valor
        linea._history_user = usuario
        linea.save()
    for linea in actuales.values():
        linea._history_user = usuario
        linea.delete()


def _validar_credito(valor, fecha, detalle):
    if valor is None or valor <= 0:
        raise ValidationError("El valor de la deuda debe ser mayor que cero.")
    if valor > TOTAL_MAXIMO:
        raise ValidationError("El valor de la deuda es demasiado grande.")
    if fecha > timezone.localdate():
        raise ValidationError("La fecha del crédito no puede ser futura.")
    if len(detalle) > LARGO_DETALLE:
        raise ValidationError(f"El detalle puede tener máximo {LARGO_DETALLE} caracteres.")


def _validar_tope(cuenta, valor, sin=None):
    """Los créditos de un día no pueden superar lo que se le entregó al vendedor."""
    otros = cuenta.creditos.exclude(pk=sin).aggregate(total=Sum("valor"))["total"] or 0
    entregado = cuenta.despacho.total
    if otros + valor > entregado:
        raise ValidationError(
            f"Los créditos del día ({formato_cop(otros + valor)}) superarían lo despachado a "
            f"{cuenta.empleado} ({formato_cop(entregado)}). Revisa el valor."
        )


def _exigir_sin_cobrar(credito):
    if credito.pagado:
        raise ValidationError(
            f"El negocio ya cobró el crédito de {credito.cliente}: deshaz el cobro antes de cambiarlo o quitarlo."
        )


def _validar_medio(medio):
    if medio not in Credito.Medio.values:
        raise ValidationError("Elige cómo se cobró: efectivo o transferencia.")


def _marcar_cobrado(credito, medio, usuario, cobrado_en=None, motivo="Pago del cliente"):
    credito.pagado = True
    credito.pagado_en = timezone.now()
    credito.pagado_por = usuario
    credito.medio_pago = medio
    credito.cobrado_en = cobrado_en
    return _guardar(credito, usuario, motivo)


@transaction.atomic
def agregar_credito(cuenta, cliente, valor, fecha, detalle, usuario, cobrado_con="", lineas=None):
    """Lo que un cliente quedó debiendo. Queda a nombre del cliente y del vendedor de la cuenta.

    Con `lineas` ({item_id: cantidad}) es un crédito por productos del despacho y su valor sale de
    sus precios; sin ellas, un monto. Con `cobrado_con` (medio de pago) queda ya cobrado por el negocio.
    """
    cuenta = _cuenta_bloqueada(cuenta.pk)
    _exigir_sin_recibir(cuenta)
    armadas = _armar_lineas(cuenta, lineas) if lineas is not None else None
    if armadas:
        valor = sum(v for _, _, v in armadas)
    detalle = (detalle or "").strip()
    _validar_credito(valor, fecha, detalle)
    _validar_tope(cuenta, valor)
    if cobrado_con:
        _validar_medio(cobrado_con)
    credito = Credito(cliente=cliente, vendedor=cuenta.empleado, cuenta=cuenta, valor=valor, fecha=fecha, detalle=detalle)
    _guardar(credito, usuario)
    if armadas:
        _guardar_lineas(credito, armadas, usuario)
    if cobrado_con:
        _marcar_cobrado(credito, cobrado_con, usuario)
    _marcar_en_proceso(cuenta, usuario)
    return credito


@transaction.atomic
def editar_credito(credito, cliente, valor, fecha, detalle, usuario, lineas=None):
    """Sin `lineas` queda como crédito por monto (se quitan los productos que tuviera)."""
    cuenta = _cuenta_bloqueada(credito.cuenta_id)
    _exigir_sin_recibir(cuenta)
    credito = Credito.objects.select_for_update().get(pk=credito.pk)
    _exigir_sin_cobrar(credito)
    armadas = _armar_lineas(cuenta, lineas, sin_credito=credito.pk) if lineas is not None else []
    if armadas:
        valor = sum(v for _, _, v in armadas)
    detalle = (detalle or "").strip()
    _validar_credito(valor, fecha, detalle)
    _validar_tope(cuenta, valor, sin=credito.pk)
    credito.cliente, credito.valor, credito.fecha, credito.detalle = cliente, valor, fecha, detalle
    _guardar(credito, usuario)
    _guardar_lineas(credito, armadas, usuario)
    return credito


@transaction.atomic
def quitar_credito(credito, usuario):
    cuenta = _cuenta_bloqueada(credito.cuenta_id)
    _exigir_sin_recibir(cuenta)
    _exigir_sin_cobrar(Credito.objects.select_for_update().get(pk=credito.pk))
    credito._change_reason = f"Quitado por {usuario}"
    credito.delete()


@transaction.atomic
def cobrar_credito(credito, medio, usuario):
    """El cliente pagó su deuda al negocio (Gestión o Admin), antes o después de la entrega.

    Si fue antes, el vendedor tampoco entrega ese valor: ya lo tiene el negocio. Su ganancia no cambia.
    """
    credito = Credito.objects.select_for_update().select_related("cuenta").get(pk=credito.pk)
    if credito.pagado:
        raise ValidationError(f"El crédito de {credito.cliente} ya estaba cobrado.")
    _validar_medio(medio)
    return _marcar_cobrado(credito, medio, usuario)


@transaction.atomic
def deshacer_cobro(credito, usuario):
    """Corrige un cobro marcado por error, solo mientras la cuenta del vendedor no se haya recibido."""
    _exigir_sin_recibir(_cuenta_bloqueada(credito.cuenta_id))
    credito = Credito.objects.select_for_update().get(pk=credito.pk)
    if not credito.pagado:
        raise ValidationError(f"El crédito de {credito.cliente} no estaba cobrado.")
    credito.pagado, credito.pagado_en, credito.pagado_por, credito.medio_pago = False, None, None, ""
    return _guardar(credito, usuario, "Cobro deshecho")


# ───────── Paso 3: cerrar la cuenta ─────────


def creditos_para_cobrar_en_entrega(vendedor, excluir_cuentas=()):
    """Créditos sin pagar del vendedor, de días cuya cuenta ya se recibió, que puede traer cobrados.

    Los de días que aún no se reciben no salen: se arreglan en su propia cuenta.
    """
    return (
        Credito.objects.filter(vendedor=vendedor, pagado=False, cuenta__estado=CuentaDia.Estado.RECIBIDA)
        .exclude(cuenta__in=list(excluir_cuentas))
        .select_related("cliente", "cuenta__despacho")
        .prefetch_related("items__item__producto")
        .order_by("fecha", "pk")
    )


def _creditos_a_cobrar(ids, vendedor, cuentas):
    """Bloquea y valida los créditos anteriores que el repartidor trae cobrados en esta entrega."""
    ids = {pk for pk in ids if pk}
    if not ids:
        return []
    creditos = list(Credito.objects.select_for_update().filter(pk__in=ids).select_related("cliente", "cuenta"))
    if len(creditos) != len(ids):
        raise ValidationError("Uno de los créditos anteriores ya no existe. Recarga la página.")
    recibiendo = {c.pk for c in cuentas}
    for credito in creditos:
        if credito.vendedor_id != vendedor.pk:
            raise ValidationError(f"El crédito de {credito.cliente} es de otro repartidor.")
        if credito.pagado:
            raise ValidationError(f"El crédito de {credito.cliente} ya estaba cobrado. Recarga la página.")
        if credito.cuenta_id in recibiendo or credito.cuenta.estado != CuentaDia.Estado.RECIBIDA:
            raise ValidationError(f"El crédito de {credito.cliente} es de una cuenta que todavía no se ha recibido.")
    return creditos


def repartir_ganancia_de_hoy(calculadas, modo):
    """{cuenta_id: ganancia pagada hoy}. Con «Pagar hoy» se queda su ganancia de todo lo cobrado.

    Varios días juntos: el tope es el total cobrado (un día con todo a crédito se cubre con el
    efectivo de otro día). Primero cada día con lo suyo y lo que sobre, a los días que no alcanzaron.
    """
    pagos = {cuenta.pk: t.pagada_hoy(modo) for cuenta, t in calculadas}
    if modo != CuentaDia.ModoComision.PAGAR_HOY:
        return pagos
    sobrante = sum(t.cobrado for _, t in calculadas) - sum(pagos.values())
    for cuenta, t in calculadas:
        falta = t.comision - pagos[cuenta.pk]
        extra = max(0, min(falta, sobrante))
        pagos[cuenta.pk] += extra
        sobrante -= extra
    return pagos


@transaction.atomic
def recibir_cuentas(cuentas, modo, monto, medio, usuario, efectivo=0, transferencia=0, creditos=()):
    """Cierra una o varias cuentas del mismo vendedor con una sola recepción de dinero.

    Guarda en cada cuenta la foto de sus totales y del porcentaje aplicado, causa la comisión en el
    libro del vendedor y, si se paga hoy, registra también el pago.

    `creditos`: ids de créditos de días anteriores (cuentas ya recibidas) que el repartidor trae
    cobrados. Solo su valor se suma a lo que debe entregar (sin comisión: ya se causó el día de la
    venta) y quedan pagados con esta entrega; los que no vengan aquí siguen pendientes.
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
    pagos = repartir_ganancia_de_hoy(calculadas, modo)
    anteriores = _creditos_a_cobrar(creditos, vendedor, bloqueadas)
    cobrados = sum(c.valor for c in anteriores)
    esperado = sum(t.cobrado - pagos[cuenta.pk] for cuenta, t in calculadas) + cobrados

    recepcion = Recepcion(
        vendedor=vendedor,
        monto_recibido=monto,
        medio_pago=medio,
        monto_efectivo=efectivo,
        monto_transferencia=transferencia,
        dinero_esperado=esperado,
        diferencia=calculos.diferencia(monto, esperado),
        total_creditos_cobrados=cobrados,
    )
    _guardar(recepcion, usuario)
    medio_credito = medio if medio in Credito.Medio.values else ""  # mixto: no se sabe cuál
    for credito in anteriores:
        _marcar_cobrado(credito, medio_credito, usuario, cobrado_en=recepcion, motivo="Cobrado en la entrega del repartidor")

    for cuenta, t in calculadas:
        cuenta.estado = CuentaDia.Estado.RECIBIDA
        cuenta.porcentaje_aplicado = t.porcentaje
        cuenta.total_entregado = t.entregado
        cuenta.total_devuelto = t.devuelto
        cuenta.total_vendido = t.vendido
        cuenta.total_creditos = t.creditos
        cuenta.comision = t.comision
        cuenta.comision_modo = modo
        cuenta.dinero_esperado = t.cobrado - pagos[cuenta.pk]
        cuenta.recepcion = recepcion
        _guardar(cuenta, usuario, "Cuenta recibida")
        if t.comision:
            _guardar(ComisionMovimiento(empleado=vendedor, cuenta=cuenta, tipo=ComisionMovimiento.Tipo.CAUSADA, valor=t.comision), usuario)
            # Con «Pagar hoy» se paga lo que alcanzó de lo cobrado; el resto queda en su saldo.
            if pagos[cuenta.pk]:
                _guardar(ComisionMovimiento(empleado=vendedor, cuenta=cuenta, tipo=ComisionMovimiento.Tipo.PAGADA, valor=pagos[cuenta.pk]), usuario)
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
