"""Formatos de presentación compartidos por plantillas y código."""

from decimal import ROUND_HALF_UP, Decimal


def formato_porcentaje(valor):
    """Porcentaje sin ceros de sobra: Decimal("20.00") -> "20%", Decimal("12.50") -> "12,5%"."""
    if valor is None or valor == "":
        return "—"
    numero = Decimal(str(valor)).normalize()
    texto = f"{numero:f}".replace(".", ",")
    return f"{texto}%"


def formato_cantidad(valor):
    """Cantidad sin ceros de sobra y con coma decimal: Decimal("2.50") -> "2,5"."""
    if valor is None or valor == "":
        return "—"
    return f"{Decimal(str(valor)).normalize():f}".replace(".", ",")


def formato_cop(valor):
    """Pesos colombianos sin decimales y con punto de miles: 127000 -> "$127.000"."""
    if valor is None or valor == "":
        return "—"
    entero = int(Decimal(str(valor)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    signo = "-" if entero < 0 else ""
    return f"{signo}${abs(entero):,}".replace(",", ".")
