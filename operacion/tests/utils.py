from decimal import Decimal

from catalogo.models import Producto
from personas.models import Empleado


def crear_producto(autor, nombre="PAQUETE AREPA 300 X12 UND", tipo=Producto.Tipo.AREPAS, costo=2000):
    producto = Producto(nombre=nombre, tipo=tipo, costo_unitario=costo)
    producto.registrar_autor(autor)
    producto.save()
    return producto


def crear_empleado(autor, nombre="Carlos", apellido="Prueba", porcentaje="20"):
    empleado = Empleado(primer_nombre=nombre, primer_apellido=apellido, celular="300", porcentaje_ganancia=Decimal(porcentaje))
    empleado.registrar_autor(autor)
    empleado.save()
    return empleado
