"""Reglas de Entregas: cerrar la cuenta del día de cada repartidor (README: «Cierre de la cuenta»).

Devoluciones, ventas a crédito, comisión (pagar hoy o acumular), entregas parciales y dinero recibido (exactamente lo
que falta por entregar).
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
from core.permisos import puede
from personas.models import Empleado

from . import calculos
from .models import Abono, AbonoDia, ComisionMovimiento, CuentaDia, Credito, CreditoItem, Despacho, DespachoItem, Reapertura, Recepcion, Venta
from .servicios import CANTIDAD_MAXIMA, LARGO_MOTIVO, TOTAL_MAXIMO, _guardar, exigir_permiso_si_reabierta, total_linea

LARGO_DETALLE = 200
LARGO_COMENTARIO = 300
LARGO_MOTIVO_ANULACION = 100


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
    """Totales de la cuenta. Abierta: con lo registrado hasta ahora y el % actual. Recibida: la foto guardada.

    Reabierta: se recalcula, pero con el porcentaje que ya se le había aplicado.
    """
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
    porcentaje = cuenta.porcentaje_aplicado if cuenta.reabierta else cuenta.despacho.empleado.porcentaje_ganancia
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

    Lo de una entrega reabierta no cuenta hasta que se reciba otra vez. Por eso el saldo puede quedar
    negativo: ya se le había pagado una ganancia que se está corrigiendo.
    """
    tipo = ComisionMovimiento.Tipo
    vigente = Q(cuenta__isnull=True) | Q(cuenta__estado=CuentaDia.Estado.RECIBIDA)
    sumas = {"saldo": Sum("valor", filter=Q(tipo=tipo.CAUSADA) & vigente, default=0)
             - Sum("valor", filter=Q(tipo=tipo.REVERSADA), default=0)
             - Sum("valor", filter=Q(tipo=tipo.PAGADA) & vigente, default=0)}
    if desde is not None:
        creado = Q(creado_en__date__range=(desde, hasta)) & vigente
        sumas.update(
            de_cuentas=Sum("valor", filter=Q(tipo=tipo.CAUSADA, venta__isnull=True) & creado, default=0),
            de_ventas=Sum("valor", filter=Q(tipo=tipo.CAUSADA, venta__fecha__range=(desde, hasta)), default=0),
            reversada=Sum("valor", filter=Q(tipo=tipo.REVERSADA) & creado, default=0),
            pagada=Sum("valor", filter=Q(tipo=tipo.PAGADA) & creado, default=0),
        )
    return sumas


def saldo_comision(empleado):
    """Ganancia acumulada sin pagar del vendedor: Σ causadas − Σ reversadas − Σ pagadas. Negativa: se le pagó de más."""
    return ComisionMovimiento.objects.filter(empleado=empleado).aggregate(**sumas_libro())["saldo"]


def saldos_de_vendedores():
    """(lo que se les debe, lo que se les pagó de más) entre todos. No se compensan: son personas distintas."""
    saldos = [f["saldo"] for f in ComisionMovimiento.objects.values("empleado").annotate(**sumas_libro())]
    return sum(s for s in saldos if s > 0), -sum(s for s in saldos if s < 0)


def version():
    """Huella de lo que muestra Entregas: cambia si algo se crea, edita o borra en despachos, cuentas,
    créditos, recepciones, entregas parciales, ventas o comisiones. La página la compara cada 30 s para avisar de cambios."""
    partes = []
    for modelo in (Despacho, DespachoItem, CuentaDia, Credito, Recepcion, ComisionMovimiento, Venta, Abono):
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


def _exigir_sin_recibir(cuenta, usuario):
    if cuenta.recibida:
        raise ValidationError(f"La cuenta del {cuenta.fecha:%d/%m/%Y} de {cuenta.empleado} ya se recibió: no se cambia.")
    exigir_permiso_si_reabierta(cuenta, usuario)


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
    _exigir_sin_recibir(cuenta, usuario)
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


def _marcar_cobrado(credito, medio, usuario, cobrado_en=None, motivo="Pago del cliente", fecha=None):
    credito.pagado = True
    credito.pagado_en = fecha or timezone.now()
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
    _exigir_sin_recibir(cuenta, usuario)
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
    _exigir_sin_recibir(cuenta, usuario)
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
    _exigir_sin_recibir(cuenta, usuario)
    _exigir_sin_cobrar(Credito.objects.select_for_update().get(pk=credito.pk))
    credito._change_reason = f"Quitado por {usuario}"
    credito.delete()


@transaction.atomic
def cobrar_credito(credito, medio, usuario):
    """El cliente pagó su deuda al negocio (Gestión o Admin), antes o después de la entrega.

    Si fue antes, el vendedor tampoco entrega ese valor: ya lo tiene el negocio. Su ganancia no cambia.
    """
    # Primero el crédito y después su cuenta, como _creditos_a_cobrar: en otro orden se podrían trabar entre sí.
    credito = Credito.objects.select_for_update().select_related("cuenta").get(pk=credito.pk)
    exigir_permiso_si_reabierta(credito.cuenta, usuario)
    if credito.pagado:
        raise ValidationError(f"El crédito de {credito.cliente} ya estaba cobrado.")
    _exigir_sin_reservar(credito)
    _validar_medio(medio)
    return _marcar_cobrado(credito, medio, usuario)


@transaction.atomic
def deshacer_cobro(credito, usuario):
    """Corrige un cobro marcado por error, solo mientras la cuenta del vendedor no se haya recibido."""
    _exigir_sin_recibir(_cuenta_bloqueada(credito.cuenta_id), usuario)
    credito = Credito.objects.select_for_update().get(pk=credito.pk)
    if not credito.pagado:
        raise ValidationError(f"El crédito de {credito.cliente} no estaba cobrado.")
    if credito.cobrado_en_id:
        raise ValidationError(
            f"El crédito de {credito.cliente} se cobró en otra entrega ({timezone.localtime(credito.cobrado_en.creado_en):%d/%m/%Y}): "
            "deshacerlo aquí la descuadraría. Reabre esa entrega para corregirlo."
        )
    credito.pagado, credito.pagado_en, credito.pagado_por, credito.medio_pago = False, None, None, ""
    return _guardar(credito, usuario, "Cobro deshecho")


# ───────── Entregas parciales ─────────


def abonado_por_cuenta(cuentas):
    """{cuenta_id: entregado en parciales vigentes} de esas cuentas."""
    filas = (
        AbonoDia.objects.filter(cuenta__in=[c.pk for c in cuentas], abono__anulado=False)
        .values("cuenta")
        .annotate(total=Sum("valor"))
        .values_list("cuenta", "total")
    )
    return dict(filas)


def dias_por_abonar(vendedor, bloquear=False):
    """([(cuenta, lo que le falta ese día)] de la más vieja a la nueva, total que falta entre todas).

    Entran las cuentas sin recibir que no están reabiertas. El total es el de «recibir juntos» menos lo
    ya entregado; ningún día recibe más de lo que debe por sí solo.
    """
    cuentas = (
        pendientes()
        .filter(despacho__empleado=vendedor, recepcion__isnull=True)
        .select_related("despacho__empleado")
        .order_by("despacho__fecha")
    )
    cuentas = list(cuentas.select_for_update() if bloquear else cuentas)
    modo = CuentaDia.ModoComision.PAGAR_HOY
    calculadas = [(cuenta, totales(cuenta)) for cuenta in cuentas]
    pagos = repartir_ganancia_de_hoy(calculadas, modo)
    abonos = abonado_por_cuenta(cuentas)
    falta = sum(t.cobrado - pagos[cuenta.pk] for cuenta, t in calculadas) - sum(abonos.values())
    dias = [(cuenta, max(0, t.dinero_a_recibir(modo) - abonos.get(cuenta.pk, 0))) for cuenta, t in calculadas]
    return dias, max(0, falta)


def repartir_abono(dias, valor):
    """[(cuenta, parte)]: cubre primero el día más viejo."""
    partes = []
    for cuenta, falta in dias:
        parte = min(valor, falta)
        if parte > 0:
            partes.append((cuenta, parte))
            valor -= parte
    return partes


@transaction.atomic
def registrar_abono(vendedor, valor, medio, usuario, efectivo=0, transferencia=0, visto=None):
    """Recibe una parte de lo que debe el vendedor. Las cuentas siguen abiertas.

    Siempre es menos de lo que falta: entregar todo es recibir la cuenta. `visto` es lo que la pantalla
    decía que faltaba: si ya cambió, no se registra.
    """
    if not puede(usuario, "entregas", "recibir"):
        raise ValidationError("No tienes permiso para recibir dinero.")
    if medio not in Recepcion.Medio.values:
        raise ValidationError("Elige el medio de pago.")
    dias, falta = dias_por_abonar(vendedor, bloquear=True)
    if not dias:
        raise ValidationError(f"{vendedor} no tiene cuentas pendientes.")
    if visto is not None and visto != falta:
        raise ValidationError(f"La cuenta cambió: ahora faltan {formato_cop(falta)} por entregar. Revisa el valor.")
    if not falta:
        raise ValidationError(f"{vendedor} no debe dinero: recibe la cuenta.")
    if valor <= 0:
        raise ValidationError("El valor debe ser mayor que cero.")
    if valor >= falta:
        raise ValidationError(
            f"Una entrega parcial debe ser menor que lo que falta ({formato_cop(falta)}). Si entrega todo, recibe la cuenta."
        )
    if medio == Recepcion.Medio.MIXTO:
        if efectivo + transferencia != valor:
            raise ValidationError("En pago mixto, efectivo + transferencia debe sumar el valor entregado.")
    else:
        efectivo = valor if medio == Recepcion.Medio.EFECTIVO else 0
        transferencia = valor if medio == Recepcion.Medio.TRANSFERENCIA else 0

    abono = Abono(vendedor=vendedor, valor=valor, medio_pago=medio, monto_efectivo=efectivo, monto_transferencia=transferencia)
    _guardar(abono, usuario, "Entrega parcial")
    for cuenta, parte in repartir_abono(dias, valor):
        AbonoDia.objects.create(abono=abono, cuenta=cuenta, valor=parte)
        _marcar_en_proceso(cuenta, usuario)
    return abono


def salidas_de_un_exceso(cuentas):
    """Qué se puede hacer si lo entregado en parciales supera lo que ahora debe en estas cuentas.

    TODO(decidir): si ese excedente se le puede devolver o dejar a favor. Hoy solo se corrige.
    """
    ids = [c.pk for c in cuentas]
    recibidas = sorted(
        {
            parte.cuenta.fecha
            for parte in AbonoDia.objects.filter(
                abono__in=AbonoDia.objects.filter(cuenta__in=ids, abono__anulado=False).values("abono"),
                cuenta__estado=CuentaDia.Estado.RECIBIDA,
            ).select_related("cuenta__despacho")
        }
    )
    if recibidas:
        fechas = ", ".join(f"{f:%d/%m}" for f in recibidas)
        salidas = [f"El Super admin puede reabrir la entrega del {fechas} y anular la entrega parcial"]
    else:
        salidas = ["Anula una entrega parcial"]
    otras = pendientes().filter(despacho__empleado=cuentas[0].empleado, recepcion__isnull=True).exclude(pk__in=ids)
    if not any(c.reabierta for c in cuentas) and otras.exists():
        salidas.append("o recibe junto con otros días pendientes")
    return ", ".join(salidas) + "."


@transaction.atomic
def anular_abono(abono, motivo, usuario):
    """Anula una entrega parcial registrada por error. Solo mientras sus días no se hayan recibido."""
    if not puede(usuario, "entregas", "anular_abono"):
        raise ValidationError("No tienes permiso para anular entregas parciales.")
    motivo = " ".join((motivo or "").split())
    if not motivo:
        raise ValidationError("Escribe por qué se anula.")
    if len(motivo) > LARGO_MOTIVO_ANULACION:
        raise ValidationError(f"El motivo puede tener máximo {LARGO_MOTIVO_ANULACION} caracteres.")
    # Primero las cuentas, en el mismo orden que al recibirlas.
    cuentas = list(
        CuentaDia.objects.select_for_update()
        .filter(pk__in=AbonoDia.objects.filter(abono=abono).values("cuenta"))
        .select_related("despacho__empleado")
        .order_by("despacho__fecha")
    )
    abono = Abono.objects.select_for_update().get(pk=abono.pk)
    if abono.anulado:
        raise ValidationError("Esa entrega parcial ya estaba anulada.")
    for cuenta in cuentas:
        if cuenta.recibida:
            raise ValidationError(
                f"Esta entrega parcial cubre la cuenta del {cuenta.fecha:%d/%m/%Y}, que ya se recibió: "
                "para anularla, el Super admin tiene que reabrir esa entrega."
            )
        exigir_permiso_si_reabierta(cuenta, usuario)
    abono.anulado, abono.anulado_en, abono.anulado_por, abono.motivo_anulacion = True, timezone.now(), usuario, motivo
    return _guardar(abono, usuario, f"Anulada: {motivo}"[:LARGO_MOTIVO])


# ───────── Paso 3: cerrar la cuenta ─────────


def creditos_que_trajo(recepcion):
    """Ids de los créditos anteriores que traía cobrados una entrega reabierta, al reabrirla."""
    return set(recepcion.reaperturas.last().antes["creditos"]) if recepcion is not None and recepcion.reabierta else set()


def creditos_reservados(sin_recepcion=None):
    """{crédito_id: recepción} de los que trajo cobrados una entrega que ahora está reabierta.

    Ese dinero ya se recibió: se confirma o se suelta al recibirla otra vez. Cobrarlo por otro lado lo
    contaría dos veces.
    """
    abiertas = Recepcion.objects.filter(reabierta=True).exclude(pk=sin_recepcion.pk if sin_recepcion else None)
    return {pk: r for r in abiertas.select_related("vendedor").prefetch_related("reaperturas") for pk in creditos_que_trajo(r)}


def _exigir_sin_reservar(credito, recepcion=None):
    reservada = creditos_reservados(recepcion).get(credito.pk)
    if reservada:
        raise ValidationError(
            f"El crédito de {credito.cliente} lo trajo cobrado {reservada.vendedor} en una entrega que está reabierta: "
            "se confirma cuando el Super admin la reciba otra vez."
        )


def creditos_para_cobrar_en_entrega(vendedor, excluir_cuentas=(), recepcion=None):
    """Créditos sin pagar del vendedor, de días cuya cuenta ya se recibió, que puede traer cobrados.

    Los de días que aún no se reciben no salen: se arreglan en su propia cuenta. Al corregir una entrega
    (`recepcion`) salen además los que ella misma traía, aunque su cuenta también esté reabierta.
    """
    return (
        Credito.objects.filter(vendedor=vendedor, pagado=False)
        .filter(Q(cuenta__estado=CuentaDia.Estado.RECIBIDA) | Q(pk__in=creditos_que_trajo(recepcion)))
        .exclude(pk__in=creditos_reservados(recepcion))
        .exclude(cuenta__in=list(excluir_cuentas))
        .select_related("cliente", "cuenta__despacho")
        .prefetch_related("items__item__producto")
        .order_by("fecha", "pk")
    )


def _creditos_a_cobrar(ids, vendedor, cuentas, recepcion=None):
    """Bloquea y valida los créditos anteriores que el repartidor trae cobrados en esta entrega."""
    ids = {pk for pk in ids if pk}
    if not ids:
        return []
    creditos = list(Credito.objects.select_for_update().filter(pk__in=ids).select_related("cliente", "cuenta"))
    if len(creditos) != len(ids):
        raise ValidationError("Uno de los créditos anteriores ya no existe. Recarga la página.")
    recibiendo = {c.pk for c in cuentas}
    propios = creditos_que_trajo(recepcion)
    for credito in creditos:
        _exigir_sin_reservar(credito, recepcion)
        if credito.vendedor_id != vendedor.pk:
            raise ValidationError(f"El crédito de {credito.cliente} es de otro repartidor.")
        if credito.pagado:
            raise ValidationError(f"El crédito de {credito.cliente} ya estaba cobrado. Recarga la página.")
        if credito.cuenta_id in recibiendo or (credito.cuenta.estado != CuentaDia.Estado.RECIBIDA and credito.pk not in propios):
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
def recibir_cuentas(cuentas, modo, monto, medio, usuario, efectivo=0, transferencia=0, creditos=(), visto=None):
    """Cierra una o varias cuentas del mismo vendedor con una sola recepción de dinero.

    Guarda en cada cuenta la foto de sus totales y del porcentaje aplicado, causa la comisión en el
    libro del vendedor y, si se paga hoy, registra también el pago.

    `creditos`: ids de créditos de días anteriores (cuentas ya recibidas) que el repartidor trae
    cobrados. Solo su valor se suma a lo que debe entregar (sin comisión: ya se causó el día de la
    venta) y quedan pagados con esta entrega; los que no vengan aquí siguen pendientes.

    Las entregas parciales ya recibidas se descuentan: la recepción guarda solo lo que entra al cerrar.

    `monto` None: se recibe exactamente lo que debe entregar (la pantalla no lo pregunta). `visto` es
    el valor que se mostró: si ya no es el mismo (otra persona cambió la cuenta), no se recibe.

    Una entrega reabierta se corrige sobre su misma recepción y sus mismos movimientos de ganancia: todo
    sigue contando en la fecha en que se recibió la primera vez.
    """
    if not cuentas:
        raise ValidationError("Elige al menos una cuenta para recibir.")
    if modo not in CuentaDia.ModoComision.values:
        raise ValidationError("Elige si la ganancia del vendedor se paga hoy o se acumula.")
    if medio not in Recepcion.Medio.values:
        raise ValidationError("Elige el medio de pago.")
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
        _exigir_sin_recibir(cuenta, usuario)
        if cuenta.despacho.estado != Despacho.Estado.EN_REPARTO:
            raise ValidationError(f"El despacho del {cuenta.fecha:%d/%m/%Y} todavía no ha salido.")

    corregida = _recepcion_a_corregir(bloqueadas)
    fecha_original = corregida.creado_en if corregida else None

    vendedor = bloqueadas[0].despacho.empleado
    calculadas = [(cuenta, totales(cuenta)) for cuenta in bloqueadas]
    for cuenta, t in calculadas:
        if t.creditos > t.vendido:
            raise ValidationError(
                f"Cuenta del {cuenta.fecha:%d/%m/%Y}: los créditos ({formato_cop(t.creditos)}) superan lo vendido ({formato_cop(t.vendido)}). Revisa devoluciones y créditos."
            )
    pagos = repartir_ganancia_de_hoy(calculadas, modo)
    propios = creditos_que_trajo(corregida)
    anteriores = _creditos_a_cobrar(creditos, vendedor, bloqueadas, corregida)
    cobrados = sum(c.valor for c in anteriores)
    abonado = sum(abonado_por_cuenta(bloqueadas).values())
    esperado = sum(t.cobrado - pagos[cuenta.pk] for cuenta, t in calculadas) + cobrados - abonado
    if abonado and esperado < 0:
        raise ValidationError(
            f"Ya entregó {formato_cop(abonado)} en entregas parciales, {formato_cop(-esperado)} más de lo que ahora debe. "
            f"{salidas_de_un_exceso(bloqueadas)}"
        )
    if visto is not None and visto != esperado:
        raise ValidationError(f"La cuenta cambió: ahora debe entregar {formato_cop(esperado)}. Revísala y vuelve a recibir.")
    if monto is None:
        monto = esperado
    if medio == Recepcion.Medio.MIXTO:
        if efectivo + transferencia != monto:
            raise ValidationError("En pago mixto, efectivo + transferencia debe sumar lo que debe entregar.")
    else:
        efectivo = monto if medio == Recepcion.Medio.EFECTIVO else 0
        transferencia = monto if medio == Recepcion.Medio.TRANSFERENCIA else 0

    recepcion = corregida or Recepcion(vendedor=vendedor)
    recepcion.monto_recibido = monto
    recepcion.medio_pago = medio
    recepcion.monto_efectivo = efectivo
    recepcion.monto_transferencia = transferencia
    recepcion.dinero_esperado = esperado
    recepcion.diferencia = calculos.diferencia(monto, esperado)
    recepcion.total_creditos_cobrados = cobrados
    recepcion.reabierta = False
    _guardar(recepcion, usuario, "Entrega corregida" if corregida else "Cuentas recibidas")
    medio_credito = medio if medio in Credito.Medio.values else ""  # mixto: no se sabe cuál
    for credito in anteriores:
        _marcar_cobrado(credito, medio_credito, usuario, cobrado_en=recepcion, motivo="Cobrado en la entrega del repartidor",
                        fecha=fecha_original if credito.pk in propios else None)  # uno nuevo se cobró hoy, no antes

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
        _guardar(cuenta, usuario, "Cuenta corregida" if corregida else "Cuenta recibida")
        # Con «Pagar hoy» se paga lo que alcanzó de lo cobrado; el resto queda en su saldo.
        _asentar_ganancia(cuenta, ComisionMovimiento.Tipo.CAUSADA, t.comision, usuario, fecha_original)
        _asentar_ganancia(cuenta, ComisionMovimiento.Tipo.PAGADA, pagos[cuenta.pk], usuario, fecha_original)
    return recepcion


def _asentar_ganancia(cuenta, tipo, valor, usuario, fecha=None):
    """Deja en el libro la ganancia de la cuenta. Al corregir, sobre el mismo movimiento y con la fecha original."""
    movimiento = ComisionMovimiento.objects.filter(cuenta=cuenta, tipo=tipo).first()
    if movimiento is None:
        if not valor:
            return
        movimiento = ComisionMovimiento(empleado=cuenta.empleado, cuenta=cuenta, tipo=tipo)
    movimiento.valor = valor
    _guardar(movimiento, usuario)
    if fecha and movimiento.creado_en != fecha:
        ComisionMovimiento.objects.filter(pk=movimiento.pk).update(creado_en=fecha)


def _recepcion_a_corregir(cuentas):
    """La recepción reabierta que se está corrigiendo, bloqueada; None si es una entrega nueva.

    Los días que se recibieron juntos comparten un solo pago: se corrigen juntos y sin mezclar otros.
    """
    recepciones = {c.recepcion_id for c in cuentas}
    if recepciones == {None}:
        return None
    if len(recepciones) > 1:
        raise ValidationError("Una entrega reabierta se recibe sola, sin mezclarla con otras cuentas.")
    recepcion = Recepcion.objects.select_for_update().get(pk=recepciones.pop())
    if recepcion.cuentas.count() != len(cuentas):
        raise ValidationError("Esos días se recibieron con un solo pago: corrígelos y recíbelos todos juntos.")
    return recepcion


# ───────── Reabrir una entrega recibida (solo Super admin) ─────────


def al_reabrir(recepcion):
    """Lo que va a pasar si se reabre: días que se abren, créditos que vuelven a pendientes y saldo del vendedor."""
    cuentas = list(recepcion.cuentas.select_related("despacho").order_by("despacho__fecha"))
    tipo = ComisionMovimiento.Tipo
    libro = ComisionMovimiento.objects.filter(cuenta__in=cuentas).aggregate(
        causada=Sum("valor", filter=Q(tipo=tipo.CAUSADA), default=0), pagada=Sum("valor", filter=Q(tipo=tipo.PAGADA), default=0)
    )
    return {
        "cuentas": cuentas,
        "creditos": list(recepcion.creditos_cobrados.select_related("cliente", "cuenta__despacho")),
        "saldo": saldo_comision(recepcion.vendedor) - (libro["causada"] - libro["pagada"]),
        "abonado": sum(abonado_por_cuenta(cuentas).values()),
    }


@transaction.atomic
def reabrir_entrega(recepcion, comentario, usuario):
    """Reabre todas las cuentas de una recepción para corregirlas. Deja el comentario y los valores anteriores.

    Su dinero y su ganancia dejan de contar hasta que se reciba otra vez, y los créditos anteriores que
    trajo cobrados vuelven a quedar pendientes.
    """
    if not puede(usuario, "entregas", "reabrir"):
        raise ValidationError("Solo el Super admin puede reabrir una entrega.")
    comentario = " ".join((comentario or "").split())
    if not comentario:
        raise ValidationError("Escribe por qué se reabre la entrega.")
    if len(comentario) > LARGO_COMENTARIO:
        raise ValidationError(f"El comentario puede tener máximo {LARGO_COMENTARIO} caracteres.")
    # Mismo orden de bloqueo que recibir_cuentas: primero las cuentas, después la recepción.
    cuentas = list(
        CuentaDia.objects.select_for_update().filter(recepcion=recepcion).select_related("despacho__empleado").order_by("despacho__fecha")
    )
    recepcion = Recepcion.objects.select_for_update().get(pk=recepcion.pk)
    if recepcion.reabierta:
        raise ValidationError("Esta entrega ya estaba reabierta.")
    creditos = list(Credito.objects.select_for_update().filter(cobrado_en=recepcion))
    antes = {
        "monto": recepcion.monto_recibido,
        "medio_pago": recepcion.medio_pago,
        "efectivo": recepcion.monto_efectivo,
        "transferencia": recepcion.monto_transferencia,
        "esperado": recepcion.dinero_esperado,
        "diferencia": recepcion.diferencia,
        "modo": cuentas[0].comision_modo,
        "creditos": [c.pk for c in creditos],
        "cuentas": [
            {"cuenta": c.pk, "vendido": c.total_vendido, "creditos": c.total_creditos, "comision": c.comision, "devuelto": c.total_devuelto}
            for c in cuentas
        ],
    }
    reapertura = _guardar(Reapertura(recepcion=recepcion, comentario=comentario, antes=antes), usuario)
    motivo = f"Reabierta: {comentario}"[:LARGO_MOTIVO]
    for credito in creditos:
        credito.pagado, credito.pagado_en, credito.pagado_por = False, None, None
        credito.medio_pago, credito.cobrado_en = "", None
        _guardar(credito, usuario, "Entrega reabierta")
    for cuenta in cuentas:
        cuenta.estado = CuentaDia.Estado.EN_PROCESO
        _guardar(cuenta, usuario, motivo)
    recepcion.reabierta = True
    _guardar(recepcion, usuario, motivo)
    return reapertura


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
