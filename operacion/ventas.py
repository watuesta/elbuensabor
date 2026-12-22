"""Reglas de la venta genérica: una venta de contado por fuera de un despacho.

Si la hizo un repartidor, su porcentaje de esa venta se suma a su ganancia acumulada (se le paga
en Entregas, como lo acumulado). Sin vendedor es una venta directa: no hay comisión, queda quién
la registró. Las vistas solo llaman a estas funciones.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.formato import formato_cop
from personas.models import Empleado

from . import calculos
from .entregas import saldo_comision
from .models import ComisionMovimiento, Recepcion, Venta, VentaItem
from .servicios import LARGO_MOTIVO, TOTAL_MAXIMO, _guardar, precio_actual, total_linea

LARGO_NOTA = 200


@transaction.atomic
def registrar_venta(fecha, vendedor, cliente, medio, lineas, usuario, nota=""):
    """Guarda la venta con sus líneas (producto, cantidad) y, si hay vendedor, causa su ganancia.

    El precio de cada línea es el costo actual del producto y queda copiado en la venta.
    """
    if medio not in Venta.Medio.values:
        raise ValidationError("Elige el medio de pago: efectivo o transferencia.")
    if not lineas:
        raise ValidationError("Agrega al menos un producto.")
    if fecha > timezone.localdate():
        raise ValidationError("La fecha de la venta no puede ser futura.")
    nota = " ".join((nota or "").split())
    if len(nota) > LARGO_NOTA:
        raise ValidationError(f"La nota puede tener máximo {LARGO_NOTA} caracteres.")
    if vendedor is not None:
        if not vendedor.es_repartidor:
            raise ValidationError(f"{vendedor} es de producción: solo los repartidores ganan porcentaje por ventas.")
        if not vendedor.activo:
            raise ValidationError(f"{vendedor} está inactivo: elige otro vendedor.")

    items = []
    for producto, cantidad in lineas:
        precio = precio_actual(producto)
        items.append(VentaItem(producto=producto, cantidad=cantidad, precio_unitario=precio, total=total_linea(cantidad, precio)))
    total = sum(item.total for item in items)
    if total > TOTAL_MAXIMO:
        raise ValidationError("El valor de la venta es demasiado grande. Revisa las cantidades.")

    porcentaje = vendedor.porcentaje_ganancia if vendedor else None
    venta = Venta(
        fecha=fecha,
        vendedor=vendedor,
        cliente=cliente,
        medio_pago=medio,
        total=total,
        porcentaje_aplicado=porcentaje,
        comision=calculos.comision(total, porcentaje) if vendedor else 0,
        nota=nota,
    )
    _guardar(venta, usuario)
    for item in items:
        item.venta = venta
    VentaItem.objects.bulk_create(items)
    if venta.comision:
        _guardar(ComisionMovimiento(empleado=vendedor, venta=venta, tipo=ComisionMovimiento.Tipo.CAUSADA, valor=venta.comision), usuario)
    return venta


@transaction.atomic
def anular_venta(venta, motivo, usuario):
    """Anula la venta (borrado lógico): deja de contar en ventas y su ganancia sale del saldo del vendedor."""
    venta = Venta.objects.select_for_update().get(pk=venta.pk)
    if not venta.activo:
        raise ValidationError("Esta venta ya estaba anulada.")
    motivo = " ".join((motivo or "").split())
    if not motivo:
        raise ValidationError("Escribe por qué se anula la venta.")
    if len(motivo) > LARGO_MOTIVO:
        raise ValidationError(f"El motivo puede tener máximo {LARGO_MOTIVO} caracteres.")
    if venta.comision:
        vendedor = Empleado.objects.select_for_update().get(pk=venta.vendedor_id)
        saldo = saldo_comision(vendedor)
        if saldo < venta.comision and Recepcion.objects.filter(vendedor=vendedor, reabierta=True).exists():
            # Su saldo no cuenta la entrega que se está corrigiendo: todavía no se sabe si alcanza.
            raise ValidationError(f"{vendedor} tiene una entrega reabierta: cuando se reciba otra vez, podrás anular esta venta.")
        if saldo < venta.comision:
            raise ValidationError(
                f"A {vendedor} ya se le pagó la ganancia de esta venta ({formato_cop(venta.comision)}) y su saldo es "
                f"{formato_cop(saldo)}: no se puede anular sin dejarle un saldo negativo."
            )
        # No se borra lo causado: se reversa, para que los periodos ya cerrados no cambien.
        _guardar(ComisionMovimiento(empleado=vendedor, venta=venta, tipo=ComisionMovimiento.Tipo.REVERSADA, valor=venta.comision), usuario)
    venta.activo = False
    venta.anulada_en = timezone.now()
    venta.anulada_por = usuario
    venta.motivo_anulacion = motivo
    return _guardar(venta, usuario, motivo)  # el motivo queda también en el historial
