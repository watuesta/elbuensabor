"""Totales de Finanzas para el Resumen del negocio (utilidad estimada)."""

from datetime import timedelta

from django.db.models import F, Sum

from .models import Compra, Gasto, PagoNomina


def totales_entre(desde, hasta):
    """Compras, nómina (valor − anticipos descontados; el abono a préstamo no la baja) y gastos entre dos fechas."""
    rango = {"fecha__range": (desde, hasta), "activo": True}
    return {
        "compras": Compra.objects.filter(**rango).aggregate(s=Sum("valor"))["s"] or 0,
        "nomina": PagoNomina.objects.filter(**rango).aggregate(s=Sum(F("valor") - F("descuento_anticipos")))["s"] or 0,
        "gastos": Gasto.objects.filter(**rango).aggregate(s=Sum("valor"))["s"] or 0,
    }


DIAS_AVISO = 3  # «vence pronto»: en 3 días o menos


def pendientes_de_pago():
    """Compras y gastos sin pagar, la que vence primero arriba (sin fecha límite al final)."""
    orden = (F("fecha_limite").asc(nulls_last=True), "fecha", "pk")
    compras = Compra.objects.filter(activo=True, pagada=False).select_related("proveedor").order_by(*orden)
    gastos = Gasto.objects.filter(activo=True, pagada=False).order_by(*orden)
    clave = lambda f: (f.fecha_limite is None, f.fecha_limite or f.fecha, f.fecha)
    return sorted([*compras, *gastos], key=clave)


def nombre_factura(factura):
    """«Molinos del Tolima» (compra) o «Servicios públicos» (gasto)."""
    return str(factura.proveedor) if isinstance(factura, Compra) else factura.get_categoria_display()


def facturas_por_pagar(hoy, limite=5):
    """Tarjeta «Facturas por pagar» del Resumen: totales y las que vencen primero."""
    pendientes = pendientes_de_pago()
    vencidas = [f for f in pendientes if f.fecha_limite and f.fecha_limite < hoy]
    pronto = [f for f in pendientes if f.fecha_limite and hoy <= f.fecha_limite <= hoy + timedelta(days=DIAS_AVISO)]
    return {
        "total": sum(f.valor for f in pendientes),
        "n": len(pendientes),
        "vencidas_n": len(vencidas),
        "vencidas_total": sum(f.valor for f in vencidas),
        "pronto_n": len(pronto),
        "lista": [{"factura": f, "nombre": nombre_factura(f), "tipo": f._meta.verbose_name} for f in pendientes[:limite]],
        "mas": max(len(pendientes) - limite, 0),
    }
