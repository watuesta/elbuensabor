"""Formatos de presentación compartidos por plantillas y código."""

from decimal import ROUND_HALF_UP, Decimal


def formato_cop(valor):
    """Pesos colombianos sin decimales y con punto de miles: 127000 -> "$127.000"."""
    if valor is None or valor == "":
        return "—"
    entero = int(Decimal(str(valor)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    signo = "-" if entero < 0 else ""
    return f"{signo}${abs(entero):,}".replace(",", ".")
