"""Códigos para las personas: PR-1001, GA-1042… Uno por registro, para buscar, imprimir o nombrar.

El código se calcula: prefijo del modelo + (1000 + id). No es la llave ni se guarda, así que cambiar un
prefijo no toca ninguna relación. El id lo entrega una secuencia de PostgreSQL: aunque varias personas
guarden al mismo tiempo, nunca sale repetido. Puede saltarse números (p. ej., si falla un guardado); si
algún día se necesita un consecutivo sin huecos (facturación DIAN), va en un campo aparte.

PREFIJOS es el único lugar donde se definen: dos letras, sin repetir.
"""

import re

BASE = 1000  # el primer registro es el 1001

PREFIJOS = {
    "Producto": "PR",
    "Empleado": "EM",
    "Cliente": "CL",
    "Usuario": "US",
    "Proveedor": "PV",
    "Compra": "CO",
    "PagoNomina": "NO",
    "Gasto": "GA",
    "Pedido": "PE",
    "Venta": "VE",
    "MovimientoCaja": "MC",
}


def codigo_de(modelo, pk):
    """`modelo` es la clase o su nombre."""
    nombre = modelo if isinstance(modelo, str) else modelo.__name__
    return f"{PREFIJOS[nombre]}-{BASE + pk}" if pk else ""


def buscar_codigo(modelo, texto):
    """(id, resto del texto) si se escribió un código de ese modelo; si no, (None, texto).

    Con guion («GA-1042») vale en cualquier parte y se quita del texto. Sin guion («ga 1042», «ga1042»)
    solo si es lo único escrito, y el texto se conserva: «no 4512» puede ser NO-4512 o parte de una nota.
    """
    texto = texto or ""
    prefijo = PREFIJOS.get(modelo.__name__)
    if not prefijo:
        return None, texto
    con_guion = re.search(rf"(?<!\w){prefijo}\s*-\s*(\d{{4,9}})(?!\w)", texto, re.IGNORECASE)
    if con_guion:
        return int(con_guion.group(1)) - BASE, f"{texto[:con_guion.start()]} {texto[con_guion.end():]}"
    solo = re.fullmatch(rf"\s*{prefijo}\s*(\d{{4,9}})\s*", texto, re.IGNORECASE)
    return (int(solo.group(1)) - BASE if solo else None), texto


class ConCodigo:
    """Mezcla para los modelos de PREFIJOS."""

    @property
    def codigo(self):
        return codigo_de(type(self), self.pk)
