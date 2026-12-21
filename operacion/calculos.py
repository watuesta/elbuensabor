"""Cálculos de dinero de la operación (docs/diseno/docs/02-reglas-de-negocio.md).

Todo en pesos enteros, redondeando al peso más cercano. La pantalla solo muestra vistas previas;
estos valores son los que valen.
"""

from decimal import ROUND_HALF_UP, Decimal


def a_pesos(valor):
    return int(Decimal(valor).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def valor_linea(cantidad, precio_unitario):
    """Valor de un ítem: cantidad × precio unitario guardado en la línea."""
    return a_pesos(Decimal(cantidad) * Decimal(precio_unitario))


def comision(base, porcentaje):
    """Lo que se le paga al vendedor: base × porcentaje.

    Es la única función que decide la comisión. Hoy la base es todo lo vendido (decisión de Will,
    como en el mockup); en Despachos se muestra sobre el total entregado como referencia.
    """
    return a_pesos(Decimal(base) * Decimal(porcentaje) / Decimal(100))


def vendido(entregado, devuelto):
    """Lo que el vendedor vendió: valor entregado − valor devuelto."""
    return entregado - devuelto


def cobrado(total_vendido, creditos):
    """Lo que el repartidor cobró en mano: lo vendido menos lo que quedó a crédito."""
    return total_vendido - creditos


def ganancia_pagada_hoy(comision, total_cobrado):
    """Con «Pagar hoy» se queda su ganancia de lo cobrado, hasta donde alcance.

    Si lo cobrado no alcanza (casi todo quedó a crédito), lo que falta se acumula: entrega $0 y el
    negocio no le entrega dinero ese día.
    """
    return max(0, min(comision, total_cobrado))


def dinero_a_recibir(total_vendido, creditos, comision_pagada_hoy):
    """Lo que el vendedor debe entregar: vendido − créditos a clientes − comisión pagada hoy.

    Los créditos sí cuentan para la comisión (la venta se hizo), pero no llegan en el dinero del día.
    """
    return total_vendido - creditos - comision_pagada_hoy


def diferencia(recibido, esperado):
    """Positiva: sobra dinero. Negativa: falta."""
    return recibido - esperado
