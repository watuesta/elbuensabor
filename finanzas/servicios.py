"""Reglas de Finanzas. El anticipo de nómina se descuenta del siguiente pago (decisión de Will).

Saldo de anticipos del empleado = Σ anticipos − Σ anticipos ya descontados (solo registros activos).
Cada pago que no es anticipo descuenta lo que haya pendiente, hasta su valor.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum

from core.formato import formato_cop
from personas.models import Empleado

from django.utils import timezone

from . import caja
from .models import AbonoCaja, MovimientoCaja, PagoNomina


def saldo_anticipos(empleado, excluir=None, hasta=None):
    """Anticipos pendientes. Con `hasta`, solo cuentan los anticipos dados hasta esa fecha."""
    pagos = PagoNomina.objects.filter(empleado=empleado, activo=True)
    if excluir is not None:
        pagos = pagos.exclude(pk=excluir)
    anticipos = Q(concepto=PagoNomina.Concepto.ANTICIPO)
    if hasta is not None:
        anticipos &= Q(fecha__lte=hasta)
    sumas = pagos.aggregate(anticipos=Sum("valor", filter=anticipos), descontado=Sum("descuento_anticipos"))
    return (sumas["anticipos"] or 0) - (sumas["descontado"] or 0)


def _bloquear_empleados(*ids):
    list(Empleado.objects.select_for_update().filter(pk__in=[i for i in ids if i]).order_by("pk"))


def _exigir_saldo_valido(empleado_id):
    if saldo_anticipos(empleado_id) < 0:
        raise ValidationError(
            "Ese anticipo ya se descontó de un pago posterior: corrige o elimina primero ese pago."
        )


def abono_de(pago):
    """El abono a préstamo escrito en ese pago, o None."""
    if pago.pk is None:
        return None
    return AbonoCaja.objects.filter(pago_nomina=pago, activo=True).select_related("movimiento").first()


def _guardar_abono_de_nomina(pago, usuario, abono):
    """`abono` = (préstamo, capital, interés) escrito en el pago; None conserva el que ya tenía.

    Crea, corrige o quita el abono del préstamo y deja `descuento_prestamo` igual a él.
    """
    actual = abono_de(pago)
    if abono is None:
        abono = (actual.movimiento, actual.capital, actual.extra) if actual else (None, 0, 0)
    prestamo, capital, interes = abono
    total = capital + interes
    if total:
        if pago.es_anticipo:
            raise ValidationError("A un anticipo no se le descuentan préstamos.")
        if prestamo is None:
            raise ValidationError("Elige a qué préstamo va el abono.")
        if prestamo.tipo != MovimientoCaja.Tipo.PRESTAMO_OTORGADO or prestamo.empleado_id != pago.empleado_id:
            raise ValidationError("Ese préstamo no es de este empleado.")
        if total > pago.pagado:
            raise ValidationError(f"El abono no puede pasar de {formato_cop(pago.pagado)}, lo que queda del pago.")
    sin_cambios = actual and total and (
        (actual.movimiento_id, actual.capital, actual.extra, actual.fecha) == (prestamo.pk, capital, interes, pago.fecha)
    )
    if actual and not sin_cambios and (not total or actual.movimiento_id != prestamo.pk):
        caja.eliminar_abono(actual, usuario, desde_nomina=True)
        actual = None
    pago.descuento_prestamo = total
    pago.save(update_fields=["descuento_prestamo"])
    if total and not sin_cambios:
        caja.guardar_abono(
            prestamo, usuario, pago.fecha, abono=actual, capital=capital, interes=interes, pago_nomina=pago
        )


def datos_clave(pago):
    """Lo que decide el descuento de un pago. Si no cambia al editar, el descuento se conserva."""
    return {"empleado_id": pago.empleado_id, "concepto": pago.concepto, "valor": pago.valor, "fecha": pago.fecha,
            "descuento_anticipos": pago.descuento_anticipos}


@transaction.atomic
def guardar_pago(pago, usuario, anterior=None, abono=None):
    """Guarda un pago de nómina calculando en el servidor cuánto anticipo se le descuenta.

    `anterior` son los `datos_clave` del pago antes de editarlo (None si es nuevo). Solo se
    descuentan anticipos dados hasta la fecha del pago. `abono` = (préstamo, capital, interés), o None
    para dejar el que tenga.
    """
    anterior_empleado_id = anterior["empleado_id"] if anterior else None
    _bloquear_empleados(pago.empleado_id, anterior_empleado_id)
    sin_cambios = anterior is not None and all(
        getattr(pago, campo) == valor for campo, valor in anterior.items() if campo != "descuento_anticipos"
    )
    if pago.es_anticipo:
        pago.descuento_anticipos = 0
    elif sin_cambios:
        pago.descuento_anticipos = anterior["descuento_anticipos"]
    else:
        pendiente = max(0, saldo_anticipos(pago.empleado_id, excluir=pago.pk, hasta=pago.fecha))
        pago.descuento_anticipos = min(pendiente, pago.valor)
    pago.registrar_autor(usuario)
    pago.save()
    _guardar_abono_de_nomina(pago, usuario, abono)
    for empleado_id in {pago.empleado_id, anterior_empleado_id} - {None}:
        _exigir_saldo_valido(empleado_id)
    return pago


@transaction.atomic
def eliminar_pago(pago, usuario):
    """Borrado lógico. Un anticipo ya descontado no se puede eliminar sin corregir antes ese pago."""
    _bloquear_empleados(pago.empleado_id)
    abono = abono_de(pago)
    if abono:
        caja.eliminar_abono(abono, usuario, desde_nomina=True)
    pago.activo = False
    pago.registrar_autor(usuario)
    pago._change_reason = f"Eliminado por {usuario}"
    pago.save(update_fields=["activo", "actualizado_por", "actualizado_en"])
    _exigir_saldo_valido(pago.empleado_id)
    return pago


def describir_descuento(pago):
    if not pago.descuento_anticipos:
        return ""
    return f"{formato_cop(pago.valor)} − anticipo {formato_cop(pago.descuento_anticipos)}"


# ───────── Facturas por pagar (Compras y Gastos) ─────────


@transaction.atomic
def registrar_pago(factura, fecha, medio, usuario):
    """Pago total de una compra o gasto que estaba por pagar."""
    factura = type(factura).objects.select_for_update().get(pk=factura.pk)
    if factura.pagada:
        raise ValidationError("Esta factura ya estaba pagada.")
    if fecha > timezone.localdate() or fecha < factura.fecha:
        raise ValidationError("La fecha del pago debe estar entre la fecha de la factura y hoy.")
    factura.pagada, factura.fecha_pago, factura.medio_pago = True, fecha, medio
    factura.registrar_autor(usuario)
    factura._change_reason = "Pago registrado"
    factura.save()
    return factura
