"""Totales de Finanzas para el Resumen del negocio (utilidad estimada)."""

from django.db.models import F, Sum

from .models import Compra, Gasto, PagoNomina


def totales_entre(desde, hasta):
    """Compras, nómina (lo que salió de caja: valor − anticipos descontados) y gastos entre dos fechas."""
    rango = {"fecha__range": (desde, hasta), "activo": True}
    return {
        "compras": Compra.objects.filter(**rango).aggregate(s=Sum("valor"))["s"] or 0,
        "nomina": PagoNomina.objects.filter(**rango).aggregate(s=Sum(F("valor") - F("descuento_anticipos")))["s"] or 0,
        "gastos": Gasto.objects.filter(**rango).aggregate(s=Sum("valor"))["s"] or 0,
    }
