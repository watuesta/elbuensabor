from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from catalogo.models import Producto
from operacion.models import Despacho, Pedido
from personas.models import Cliente, Empleado


class SeedDemoTests(TestCase):
    def test_no_corre_en_produccion(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.assertFalse(Producto.objects.exists())

    @override_settings(DEBUG=True)
    def test_carga_los_datos_del_mockup_sin_duplicar(self):
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.assertEqual(Producto.objects.count(), 3)
        self.assertEqual(Empleado.objects.count(), 2)
        self.assertEqual(Cliente.objects.count(), 2)
        self.assertIsNone(Producto.objects.get(nombre="MASA BLANCA POR KG").costo_unitario)
        self.assertEqual(Producto.objects.get(nombre="PAQUETE AREPA 300 X12 UND").unidad, "PAQUETE")
        totales = sorted(d.total for d in Despacho.objects.all())
        self.assertEqual(totales, [74400, 127000])  # Carlos con el pedido #1 del calendario (mockup)
        self.assertEqual(sorted(Pedido.objects.values_list("estado", flat=True)), ["ACTIVO", "CANCELADO", "ENTREGADO"])
