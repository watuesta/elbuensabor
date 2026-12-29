"""Completa los datos de `seed_demo` con lo que las capturas de Ayuda necesitan. Todo es inventado.

Lo ejecuta capturar.py con `manage.py shell`, solo sobre la base aparte. Al final imprime una sesión
abierta por rol, para que el navegador entre sin escribir contraseñas.
"""

import json
from datetime import time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import connection
from django.test import Client
from django.utils import timezone

from catalogo.models import Producto
from finanzas import caja
from finanzas.models import Compra, Gasto, MovimientoCaja, Proveedor
from operacion import entregas, servicios, ventas
from operacion.models import CuentaDia, Pedido, Recepcion
from personas.models import Cliente, Empleado
from usuarios.models import Usuario

if not connection.settings_dict["NAME"].startswith("elbuensabor_ayuda"):
    raise SystemExit("Estos datos solo van en la base aparte de las capturas.")

R = Usuario.Rol
Usuario.objects.filter(documento="10000001").update(nombre="Laura Ríos", email="laura@ejemplo.test")
Usuario.objects.filter(documento="10000002").update(nombre="Diego Peña", email="diego@ejemplo.test")
Usuario.objects.create_user("10000003", nombre="Sonia Cruz", email="sonia@ejemplo.test", rol=R.ADMIN)
Usuario.objects.create_user("10000004", nombre="Pantalla Fábrica", rol=R.INFO)
laura = Usuario.objects.get(documento="10000001")
diego = Usuario.objects.get(documento="10000002")

hoy = timezone.localdate()
paquete = Producto.objects.get(nombre__startswith="PAQUETE AREPA")
masa = Producto.objects.get(nombre__startswith="MASA AMARILLA")
Producto.objects.filter(costo_unitario=None).update(costo_unitario=1900)
carlos = Empleado.objects.get(primer_apellido="Rodríguez")
juan = Empleado.objects.get(primer_apellido="Gómez")
marta = Cliente.objects.get(primer_apellido="Díaz")
pedro = Cliente.objects.get(primer_apellido="Ruiz")
pedro.nombre_negocio, pedro.telefono = "Cafetería El Parque", "310 000 0002"
pedro.save()
pagar_hoy = CuentaDia.ModoComision.PAGAR_HOY

# Un día ya recibido con un crédito sin pagar: es el «crédito anterior» que se cobra en Entregas.
fecha = hoy - timedelta(days=5)
item = servicios.agregar_item(juan, fecha, paquete, Decimal("30"), diego)
servicios.despachar(item.despacho, diego)
cuenta = CuentaDia.objects.get(despacho=item.despacho)
entregas.agregar_credito(cuenta, pedro, 12000, fecha, "6 paquetes de arepa", diego)
entregas.recibir_cuentas([cuenta], pagar_hoy, entregas.totales(cuenta).dinero_a_recibir(pagar_hoy), Recepcion.Medio.EFECTIVO, diego)

# Otro repartidor en la calle hoy, para que En reparto y Entregas tengan más de una tarjeta.
felipe = Empleado(primer_nombre="Felipe", primer_apellido="Castro", apodo="Pipe", celular="300 000 0006", porcentaje_ganancia=Decimal("20"))
felipe.registrar_autor(laura)
felipe.save()
servicios.agregar_item(felipe, hoy, paquete, Decimal("24"), diego)
servicios.despachar(servicios.agregar_item(felipe, hoy, masa, Decimal("5"), diego).despacho, diego)
# Ya entregó una parte: la cuenta sigue abierta.
entregas.registrar_abono(felipe, 20000, Recepcion.Medio.EFECTIVO, diego)

# Ventas de contado: una de Carlos (deja ganancia por pagar) y una directa.
ventas.registrar_venta(hoy, carlos, None, "EFECTIVO", [(paquete, Decimal("12"))], diego)
ventas.registrar_venta(hoy, None, marta, "TRANSFERENCIA", [(masa, Decimal("4"))], diego, "Venta en la fábrica")

# Pedidos: mañana hay más de los que caben en la casilla, y uno está sin repartidor.
for dias, producto, cantidad, hora, cliente, empleado in [
    (0, paquete, "15", time(7, 0), pedro, carlos),
    (1, paquete, "10", time(7, 0), marta, carlos),
    (1, masa, "6", time(8, 30), pedro, juan),
    (1, paquete, "25", time(9, 0), marta, None),
    (1, masa, "4", time(10, 0), pedro, carlos),
    (2, paquete, "30", time(6, 30), marta, juan),
]:
    pedido = Pedido(producto=producto, cantidad=Decimal(cantidad), fecha_entrega=hoy + timedelta(days=dias),
                    hora_entrega=hora, cliente=cliente, empleado=empleado)
    pedido.registrar_autor(diego)
    pedido.save()

# Facturas por pagar: una vencida y otra que vence pronto.
for factura in (
    Compra(fecha=hoy, proveedor=Proveedor.objects.get(nombre="Molinos del Tolima"), detalle="Maíz blanco · 6 bultos",
           valor=300000, pagada=False, medio_pago="", fecha_limite=hoy + timedelta(days=3)),
    Gasto(fecha=hoy, categoria="ARRIENDO", detalle="Arriendo del local", valor=650000, pagada=False, medio_pago="",
          fecha_limite=hoy + timedelta(days=2)),
):
    factura.registrar_autor(laura)
    factura.save()

ahorro = caja.guardar_movimiento(
    MovimientoCaja(tipo="AHORRO", fecha=hoy - timedelta(days=20), valor=400000, persona="Ahorro para el molino"), laura
)
caja.guardar_abono(ahorro, laura, hoy - timedelta(days=8), monto=150000, medio="EFECTIVO")
caja.guardar_abono(ahorro, laura, hoy - timedelta(days=2), monto=50000, medio="EFECTIVO", sacar=True)

sesiones = {}
for rol, documento in (("sa", "10000001"), ("gestion", "10000002"), ("admin", "10000003"), ("info", "10000004")):
    cliente = Client()
    cliente.force_login(Usuario.objects.get(documento=documento))
    sesiones[rol] = cliente.cookies[settings.SESSION_COOKIE_NAME].value
print("SESIONES=" + json.dumps(sesiones))
