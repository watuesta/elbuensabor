from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from catalogo.models import Producto
from django.utils import timezone

from operacion import entregas
from operacion.models import CuentaDia, Despacho, Pedido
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
        self.assertEqual(Empleado.objects.count(), 5)
        self.assertEqual(Empleado.objects.filter(tipo=Empleado.Tipo.PRODUCCION).count(), 3)
        self.assertEqual(Cliente.objects.count(), 2)
        self.assertIsNone(Producto.objects.get(nombre="MASA BLANCA POR KG").costo_unitario)
        self.assertEqual(Producto.objects.get(nombre="PAQUETE AREPA 300 X12 UND").unidad, "PAQUETE")
        totales = sorted(d.total for d in Despacho.objects.filter(fecha=timezone.localdate()))
        self.assertEqual(totales, [74400, 127000])  # Carlos con el pedido #1 del calendario (mockup)
        # Entregas (mockup 06): Juan Carlos con 3 días sin entregar ($235.200) y la cuenta del 17 en proceso (caso B).
        pendientes = entregas.pendientes().filter(despacho__empleado__primer_nombre="Juan")
        self.assertEqual(sum(c.despacho.total for c in pendientes), 235200)
        caso_b = pendientes.get(estado=CuentaDia.Estado.EN_PROCESO)
        self.assertEqual(entregas.totales(caso_b).dinero_a_recibir(CuentaDia.ModoComision.PAGAR_HOY), 44640)
        self.assertEqual(sorted(Pedido.objects.values_list("estado", flat=True)), ["ACTIVO", "CANCELADO", "ENTREGADO"])

    @override_settings(DEBUG=True)
    def test_se_puede_correr_otro_dia(self):
        from datetime import timedelta
        from unittest import mock

        call_command("seed_demo", stdout=open("/dev/null", "w"))
        manana = timezone.localdate() + timedelta(days=2)
        with mock.patch("django.utils.timezone.localdate", return_value=manana):
            call_command("seed_demo", stdout=open("/dev/null", "w"))

    @override_settings(DEBUG=True)
    def test_usuario_viejo_con_documento_provisional_recibe_el_del_readme(self):
        from usuarios.models import Usuario

        will = Usuario.objects.create_user("99999", email="will@ejemplo.test", nombre="Will", rol=Usuario.Rol.SUPER_ADMIN)
        will.documento = f"{will.pk:05d}"
        will.save()
        call_command("seed_demo", "--clave", "clave-local-1", stdout=open("/dev/null", "w"))
        will.refresh_from_db()
        self.assertEqual(will.documento, "10000001")
        self.assertTrue(will.check_password("clave-local-1"))
