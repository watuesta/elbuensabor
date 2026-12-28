"""Datos de ejemplo del mockup, para desarrollo.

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
from finanzas import caja, servicios as finanzas
from finanzas.models import Compra, Gasto, MovimientoCaja, PagoNomina, Proveedor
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
        will = self.usuario("10000001", "will@ejemplo.test", "Will", Usuario.Rol.SUPER_ADMIN, clave)
        gestion = self.usuario("10000002", "usuariox@ejemplo.test", "usuario x", Usuario.Rol.GESTION, clave)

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
            {"apodo": "Memín", "celular": "300 000 0001", "porcentaje_ganancia": Decimal("20")},
            will,
        )
        juan_carlos = self.crear(
            Empleado,
            {"primer_nombre": "Juan", "segundo_nombre": "Carlos", "primer_apellido": "Gómez"},
            {"celular": "300 000 0002", "porcentaje_ganancia": Decimal("20")},
            gestion,
        )
        produccion = {"tipo": Empleado.Tipo.PRODUCCION, "porcentaje_ganancia": Decimal("0")}
        rosa = self.crear(Empleado, {"primer_nombre": "Rosa", "primer_apellido": "Méndez"}, {**produccion, "celular": "300 000 0003"}, will)
        luis = self.crear(Empleado, {"primer_nombre": "Luis", "primer_apellido": "Vargas"}, {**produccion, "celular": "300 000 0004"}, will)
        ana = self.crear(Empleado, {"primer_nombre": "Ana", "primer_apellido": "Torres"}, {**produccion, "celular": "300 000 0005"}, will)
        cliente_1 = self.crear(
            Cliente,
            {"primer_nombre": "Marta", "primer_apellido": "Díaz"},
            {"telefono": "310 000 0001", "nombre_negocio": "Tienda La Esquina", "formato_direccion": "NOMENCLATURA", "via_tipo": "CALLE", "via_numero": "10", "via_cruce": "5", "via_placa": "20", "barrio": "Centro", "municipio": "Ibagué"},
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

        # Finanzas (propuesta aprobada): proveedores, compras, nómina con un anticipo y gastos del mes.
        if not Proveedor.objects.exists():
            self.finanzas(hoy, will, rosa, luis, ana)
        if not MovimientoCaja.objects.exists():
            self.movimientos_caja(hoy, will, rosa)

        self.stdout.write(self.style.SUCCESS("Datos de ejemplo cargados."))

    def finanzas(self, hoy, autor, rosa, luis, ana):
        def dia(numero):
            return min(hoy, hoy.replace(day=numero))

        def guardar(objeto):
            objeto.registrar_autor(autor)
            objeto.save()
            return objeto

        molinos = guardar(Proveedor(nombre="Molinos del Tolima", telefono="310 000 0101", nota="Maíz amarillo y blanco"))
        empaques = guardar(Proveedor(nombre="Empaques El Llano", nota="Bolsas"))
        gas = guardar(Proveedor(nombre="GasCentro", nota="Pipetas de gas"))
        sal = guardar(Proveedor(nombre="Salsamentaria Don Jorge", nota="Sal"))
        for numero, proveedor, detalle, valor, medio in [
            (3, molinos, "Maíz amarillo · 8 bultos", 320000, "TRANSFERENCIA"),
            (6, sal, "Sal · 50 kg", 45000, "EFECTIVO"),
            (10, gas, "Pipeta de gas 100 lb", 180000, "EFECTIVO"),
            (12, molinos, "Maíz blanco · 8 bultos", 400000, "TRANSFERENCIA"),
            (15, empaques, "Bolsas para paquete × 1.000", 85000, "EFECTIVO"),
            (18, molinos, "Maíz amarillo · 10 bultos", 420000, "TRANSFERENCIA"),
        ]:
            guardar(Compra(fecha=dia(numero), proveedor=proveedor, detalle=detalle, valor=valor, medio_pago=medio))
        # El anticipo de Luis (día 10) se descuenta de su salario del día 19.
        for numero, empleado, concepto, valor in [
            (5, ana, "BONIFICACION", 50000),
            (10, luis, "ANTICIPO", 50000),
            (12, rosa, "SALARIO", 180000),
            (19, rosa, "SALARIO", 180000),
            (19, luis, "SALARIO", 160000),
        ]:
            finanzas.guardar_pago(PagoNomina(fecha=dia(numero), empleado=empleado, concepto=concepto, valor=valor), autor)
        for numero, categoria, detalle, valor in [
            (4, "OTRO", "Papelería y aseo", 50000),
            (9, "MANTENIMIENTO", "Arreglo del molino", 95000),
            (14, "TRANSPORTE", "Domicilio de insumos", 25000),
            (17, "SERVICIOS", "Energía de noviembre", 140000),
        ]:
            guardar(Gasto(fecha=dia(numero), categoria=categoria, detalle=detalle, valor=valor))

    def movimientos_caja(self, hoy, autor, rosa):
        """Uno de cada caso: inversión con devolución parcial y préstamos con cuotas (una vencida)."""
        tipo = MovimientoCaja.Tipo

        def guardar(**datos):
            return caja.guardar_movimiento(MovimientoCaja(**datos), autor)

        guardar(tipo=tipo.APORTE, fecha=hoy - timedelta(days=60), valor=2000000, medio_pago="BANCO")
        guardar(tipo=tipo.RETIRO, fecha=hoy - timedelta(days=5), valor=300000)
        inversion = guardar(tipo=tipo.INVERSION, fecha=hoy - timedelta(days=50), valor=5000000, persona="Fondo de ejemplo", medio_pago="BANCO")
        caja.guardar_abono(inversion, autor, hoy - timedelta(days=10), monto=2000000, medio="BANCO")
        guardar(tipo=tipo.PRESTAMO_RECIBIDO, fecha=hoy - timedelta(days=40), valor=1200000, persona="Cooperativa de ejemplo",
                meses=6, interes_mensual=Decimal("7"), medio_pago="BANCO")
        guardar(tipo=tipo.PRESTAMO_OTORGADO, fecha=hoy - timedelta(days=28), valor=300000, empleado=rosa,
                meses=3, interes_mensual=Decimal("0"))

    def usuario(self, documento, correo, nombre, rol, clave):
        # Documentos inventados. Si ya existía (con su correo), se conserva el documento que tenga.
        usuario = Usuario.objects.filter(email=correo).first()
        creado = usuario is None
        if creado:
            usuario = Usuario(documento=documento, email=correo, nombre=nombre, rol=rol)
        elif usuario.documento_provisional and not Usuario.objects.filter(documento=documento).exists():
            # Usuario de ejemplo de antes del ingreso con documento: le pone el del README.
            usuario.documento = documento
            usuario.save(update_fields=["documento"])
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
