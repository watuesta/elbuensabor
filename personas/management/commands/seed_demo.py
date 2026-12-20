"""Datos de ejemplo del mockup (docs/diseno/docs/06-datos-de-ejemplo.md), para desarrollo.

Los marcadores del mockup ([Apellido], [Celular]…) se reemplazan por datos inventados.
Se puede correr varias veces: no duplica nada.

    python manage.py seed_demo                  # usuarios sin contraseña (usar el enlace)
    python manage.py seed_demo --clave 'xxxx'   # misma contraseña para los usuarios de ejemplo
"""

from datetime import time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from django.utils import timezone

from catalogo.models import Producto
from operacion import entregas, servicios
from operacion.models import CuentaDia, Despacho, Pedido, Recepcion
from personas.models import Cliente, Empleado
from usuarios.models import Usuario


class Command(BaseCommand):
    help = "Carga los datos de ejemplo del mockup (solo para desarrollo)."

    def add_arguments(self, parser):
        parser.add_argument("--clave", help="Contraseña para los usuarios de ejemplo.")
        parser.add_argument("--forzar", action="store_true", help="Correrlo aunque DEBUG esté apagado.")

    @transaction.atomic
    def handle(self, *args, clave=None, forzar=False, **opciones):
        if not settings.DEBUG and not forzar:
            raise CommandError("seed_demo es solo para desarrollo (DEBUG apagado). Usa --forzar si de verdad lo quieres.")
        will = self.usuario("will@ejemplo.test", "Will", Usuario.Rol.SUPER_ADMIN, clave)
        gestion = self.usuario("usuariox@ejemplo.test", "usuario x", Usuario.Rol.GESTION, clave)

        productos = [
            ("PAQUETE AREPA 300 X12 UND", Producto.Tipo.AREPAS, 2000),
            ("MASA AMARILLA SIN SAL KG", Producto.Tipo.MASA, 1800),
            ("MASA BLANCA POR KG", Producto.Tipo.MASA, None),  # sin costo: genera alerta
        ]
        paquete, masa, _ = [
            self.crear(Producto, {"nombre": nombre}, {"tipo": tipo, "costo_unitario": costo}, will)
            for nombre, tipo, costo in productos
        ]

        carlos = self.crear(
            Empleado,
            {"primer_nombre": "Carlos", "primer_apellido": "Rodríguez"},
            {"celular": "300 000 0001", "porcentaje_ganancia": Decimal("20")},
            will,
        )
        juan_carlos = self.crear(
            Empleado,
            {"primer_nombre": "Juan", "segundo_nombre": "Carlos", "primer_apellido": "Gómez"},
            {"celular": "300 000 0002", "porcentaje_ganancia": Decimal("20")},
            gestion,
        )
        self.crear(
            Empleado,
            {"primer_nombre": "Rosa", "primer_apellido": "Méndez"},
            {"tipo": Empleado.Tipo.PRODUCCION, "celular": "300 000 0003", "porcentaje_ganancia": Decimal("0")},
            will,
        )
        cliente_1 = self.crear(
            Cliente,
            {"primer_nombre": "Marta", "primer_apellido": "Díaz"},
            {"telefono": "310 000 0001", "nombre_negocio": "Tienda La Esquina", "direccion_negocio": "Calle 10 # 5-20, Centro"},
            will,
        )
        cliente_2 = self.crear(Cliente, {"primer_nombre": "Pedro", "primer_apellido": "Ruiz"}, {}, gestion)

        # Despachos de hoy (mockup 02 y 03): Carlos por despachar, Juan Carlos en reparto.
        hoy = timezone.localdate()
        if not Despacho.objects.filter(fecha=hoy, empleado__in=[carlos, juan_carlos]).exists():
            servicios.agregar_item(carlos, hoy, paquete, Decimal("50"), gestion)
            servicios.agregar_item(carlos, hoy, masa, Decimal("10"), gestion)
            servicios.agregar_item(juan_carlos, hoy, paquete, Decimal("30"), gestion)
            item = servicios.agregar_item(juan_carlos, hoy, masa, Decimal("8"), gestion)
            servicios.despachar(item.despacho, will)

        # Calendario (mockup 04): #1 entregado a Carlos hoy, #2 activo, #3 cancelado.
        if not Pedido.objects.exists():
            def pedido(producto, cantidad, dias, hora, cliente, empleado):
                nuevo = Pedido(
                    producto=producto, cantidad=Decimal(cantidad), fecha_entrega=hoy + timedelta(days=dias),
                    hora_entrega=hora, cliente=cliente, empleado=empleado,
                )
                nuevo.registrar_autor(will)
                nuevo.save()
                return nuevo

            uno = pedido(masa, "5", 4, time(8, 0), cliente_1, carlos)
            pedido(paquete, "20", 5, time(7, 30), cliente_2, juan_carlos)
            tres = pedido(masa, "3", 3, time(10, 0), cliente_1, carlos)
            servicios.entregar_al_empleado(uno, gestion)
            servicios.cancelar_pedido(tres, will)

        # Entregas (mockup 06): días anteriores al día, y Juan Carlos con 2 días más sin entregar.
        # Cada día se crea solo si ese empleado no tiene despacho esa fecha (se puede correr otro día).
        def libre(empleado, fecha):
            return not Despacho.objects.filter(empleado=empleado, fecha=fecha).exists()

        for dias in (4, 3):
            fecha = hoy - timedelta(days=dias)
            for empleado, cantidad in ((carlos, "45"), (juan_carlos, "35")):
                if libre(empleado, fecha):
                    item = servicios.agregar_item(empleado, fecha, paquete, Decimal(cantidad), gestion)
                    servicios.despachar(item.despacho, gestion)
                    cuenta = CuentaDia.objects.get(despacho=item.despacho)
                    esperado = entregas.totales(cuenta).dinero_a_recibir(CuentaDia.ModoComision.PAGAR_HOY)
                    entregas.recibir_cuentas([cuenta], CuentaDia.ModoComision.PAGAR_HOY, esperado, Recepcion.Medio.EFECTIVO, gestion)
        # Jueves 17 (caso B): 40 paquetes + 6 kg, devolvió 5 paquetes y un crédito de $20.000. En proceso.
        antier, ayer = hoy - timedelta(days=2), hoy - timedelta(days=1)
        if libre(juan_carlos, antier):
            paquetes = servicios.agregar_item(juan_carlos, antier, paquete, Decimal("40"), gestion)
            servicios.agregar_item(juan_carlos, antier, masa, Decimal("6"), gestion)
            servicios.despachar(paquetes.despacho, will)
            cuenta = CuentaDia.objects.get(despacho=paquetes.despacho)
            entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("5")}, gestion)
            entregas.agregar_credito(cuenta, cliente_1, 20000, antier, "10 PAQUETE AREPA 300 X12 UND", gestion)
        # Viernes 18: 35 paquetes, $70.000. Pendiente.
        if libre(juan_carlos, ayer):
            item = servicios.agregar_item(juan_carlos, ayer, paquete, Decimal("35"), gestion)
            servicios.despachar(item.despacho, gestion)

        self.stdout.write(self.style.SUCCESS("Datos de ejemplo cargados."))

    def usuario(self, correo, nombre, rol, clave):
        usuario, creado = Usuario.objects.get_or_create(email=correo, defaults={"nombre": nombre, "rol": rol})
        if creado or clave:
            if clave:
                usuario.set_password(clave)
            else:
                usuario.set_unusable_password()
            usuario.save()
        return usuario

    def crear(self, modelo, buscar, datos, autor):
        objeto = modelo.objects.filter(activo=True, **buscar).first()
        if objeto is None:
            objeto = modelo(**buscar, **datos)
            objeto.registrar_autor(autor)
            objeto.save()
        return objeto
