from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.tests.utils import crear_usuario
from finanzas import servicios
from finanzas.models import Compra, Gasto, PagoNomina, Proveedor
from finanzas.totales import totales_entre
from personas.models import Empleado
from usuarios.models import Usuario

R = Usuario.Rol


def crear_empleado(autor, nombre, tipo=Empleado.Tipo.PRODUCCION):
    empleado = Empleado(primer_nombre=nombre, primer_apellido="Prueba", celular="300", tipo=tipo, porcentaje_ganancia=Decimal("0"))
    empleado.registrar_autor(autor)
    empleado.save()
    return empleado


class BaseFinanzas(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(R.ADMIN)
        cls.luis = crear_empleado(cls.admin, "Luis")
        cls.rosa = crear_empleado(cls.admin, "Rosa")
        cls.hoy = timezone.localdate()

    def pago(self, empleado, concepto, valor, fecha=None):
        return servicios.guardar_pago(
            PagoNomina(empleado=empleado, concepto=concepto, valor=valor, fecha=fecha or self.hoy), self.admin
        )


class AnticiposTests(BaseFinanzas):
    def test_anticipo_se_descuenta_del_siguiente_pago(self):
        self.pago(self.luis, "ANTICIPO", 50000)
        self.assertEqual(servicios.saldo_anticipos(self.luis), 50000)
        salario = self.pago(self.luis, "SALARIO", 160000)
        self.assertEqual((salario.descuento_anticipos, salario.pagado), (50000, 110000))
        self.assertEqual(servicios.saldo_anticipos(self.luis), 0)
        # El siguiente ya no descuenta nada.
        self.assertEqual(self.pago(self.luis, "SALARIO", 160000).descuento_anticipos, 0)

    def test_anticipo_mayor_que_el_pago_queda_pendiente(self):
        self.pago(self.luis, "ANTICIPO", 100000)
        extra = self.pago(self.luis, "HORAS_EXTRA", 30000)
        self.assertEqual((extra.descuento_anticipos, extra.pagado), (30000, 0))
        self.assertEqual(servicios.saldo_anticipos(self.luis), 70000)

    def test_anticipos_son_de_cada_empleado(self):
        self.pago(self.luis, "ANTICIPO", 50000)
        self.assertEqual(self.pago(self.rosa, "SALARIO", 180000).descuento_anticipos, 0)

    def test_un_anticipo_no_descuenta_otro(self):
        self.pago(self.luis, "ANTICIPO", 50000)
        self.assertEqual(self.pago(self.luis, "ANTICIPO", 20000).descuento_anticipos, 0)
        self.assertEqual(servicios.saldo_anticipos(self.luis), 70000)

    def test_eliminar_el_pago_devuelve_el_anticipo_pendiente(self):
        self.pago(self.luis, "ANTICIPO", 50000)
        salario = self.pago(self.luis, "SALARIO", 160000)
        servicios.eliminar_pago(salario, self.admin)
        self.assertEqual(servicios.saldo_anticipos(self.luis), 50000)

    def test_no_se_elimina_un_anticipo_ya_descontado(self):
        anticipo = self.pago(self.luis, "ANTICIPO", 50000)
        self.pago(self.luis, "SALARIO", 160000)
        with self.assertRaisesMessage(ValidationError, "ya se descontó"):
            servicios.eliminar_pago(anticipo, self.admin)
        anticipo.refresh_from_db()
        self.assertTrue(anticipo.activo)

    def test_editar_un_pago_recalcula_el_descuento(self):
        self.pago(self.luis, "ANTICIPO", 50000)
        salario = self.pago(self.luis, "SALARIO", 30000)
        self.assertEqual(salario.descuento_anticipos, 30000)
        salario.valor = 160000
        anterior = servicios.datos_clave(PagoNomina.objects.get(pk=salario.pk))
        servicios.guardar_pago(salario, self.admin, anterior)
        self.assertEqual(salario.descuento_anticipos, 50000)

    def test_nomina_cuenta_lo_que_salio_de_caja(self):
        self.pago(self.luis, "ANTICIPO", 50000)
        self.pago(self.luis, "SALARIO", 160000)
        self.pago(self.rosa, "SALARIO", 180000)
        self.assertEqual(totales_entre(self.hoy, self.hoy)["nomina"], 50000 + 110000 + 180000)


class VistasFinanzasTests(BaseFinanzas):
    def setUp(self):
        self.client.force_login(self.admin)

    def test_solo_admin_y_super_admin(self):
        for rol, esperado in ((R.SUPER_ADMIN, 200), (R.GESTION, 403), (R.INFO, 403)):
            self.client.force_login(crear_usuario(rol))
            for url in ("compras", "nomina", "gastos", "proveedores"):
                with self.subTest(rol=rol, url=url):
                    self.assertEqual(self.client.get(reverse(url)).status_code, esperado)

    def test_registrar_compra_con_proveedor(self):
        respuesta = self.client.post(reverse("proveedor_rapido"), {"nombre": "Molinos del Tolima", "telefono": ""})
        self.assertEqual(respuesta.status_code, 201)
        proveedor = Proveedor.objects.get()
        datos = {"fecha": self.hoy.isoformat(), "proveedor": proveedor.pk, "detalle": "Maíz · 10 bultos", "valor": "420.000", "medio_pago": "TRANSFERENCIA"}
        respuesta = self.client.post(reverse("compras"), datos)
        self.assertRedirects(respuesta, f"{reverse('compras')}?mes={self.hoy:%Y-%m}")
        compra = Compra.objects.get()
        self.assertEqual((compra.valor, compra.creado_por), (420000, self.admin))

    def test_proveedor_duplicado_no(self):
        self.client.post(reverse("proveedor_rapido"), {"nombre": "Molinos"})
        respuesta = self.client.post(reverse("proveedor_rapido"), {"nombre": "molinos"})
        self.assertEqual(respuesta.status_code, 400)

    def test_fecha_futura_no(self):
        datos = {"fecha": (self.hoy + timedelta(days=1)).isoformat(), "categoria": "SERVICIOS", "detalle": "Luz", "valor": "1.000", "medio_pago": "EFECTIVO"}
        respuesta = self.client.post(reverse("gastos"), datos)
        self.assertContains(respuesta, "no puede ser futura")
        self.assertFalse(Gasto.objects.exists())

    def test_combustible_es_categoria(self):
        datos = {"fecha": self.hoy.isoformat(), "categoria": "COMBUSTIBLE", "detalle": "Gasolina moto", "valor": "30.000", "medio_pago": "EFECTIVO"}
        self.client.post(reverse("gastos"), datos)
        self.assertEqual(Gasto.objects.get().get_categoria_display(), "Combustible")

    def test_nomina_solo_para_produccion(self):
        repartidor = crear_empleado(self.admin, "Carlos", Empleado.Tipo.REPARTIDOR)
        datos = {"empleado": repartidor.pk, "concepto": "SALARIO", "fecha": self.hoy.isoformat(), "valor": "100.000", "medio_pago": "EFECTIVO"}
        respuesta = self.client.post(reverse("nomina"), datos)
        self.assertContains(respuesta, "Elige un empleado de producción")
        self.assertFalse(PagoNomina.objects.exists())

    def test_pago_desde_la_vista_descuenta_el_anticipo(self):
        self.pago(self.luis, "ANTICIPO", 50000)
        datos = {"empleado": self.luis.pk, "concepto": "SALARIO", "fecha": self.hoy.isoformat(), "valor": "160.000", "medio_pago": "EFECTIVO", "descuento_anticipos": "0"}
        respuesta = self.client.post(reverse("nomina"), datos, follow=True)
        self.assertContains(respuesta, "Se descontó un anticipo de $50.000")
        self.assertEqual(PagoNomina.objects.get(concepto="SALARIO").pagado, 110000)

    def test_eliminar_es_borrado_logico(self):
        gasto = Gasto(fecha=self.hoy, categoria="OTRO", detalle="Aseo", valor=5000)
        gasto.registrar_autor(self.admin)
        gasto.save()
        self.client.post(reverse("gasto_eliminar", args=[gasto.pk]))
        gasto.refresh_from_db()
        self.assertFalse(gasto.activo)
        self.assertEqual(totales_entre(self.hoy, self.hoy)["gastos"], 0)

    def test_lista_es_del_mes_elegido(self):
        mes_pasado = self.hoy.replace(day=1) - timedelta(days=1)
        for fecha, detalle in ((self.hoy, "Este mes"), (mes_pasado, "Mes pasado")):
            gasto = Gasto(fecha=fecha, categoria="OTRO", detalle=detalle, valor=1000)
            gasto.registrar_autor(self.admin)
            gasto.save()
        respuesta = self.client.get(reverse("gastos"))
        self.assertContains(respuesta, "Este mes")
        self.assertNotContains(respuesta, "Mes pasado")
        self.assertContains(self.client.get(reverse("gastos"), {"mes": f"{mes_pasado:%Y-%m}"}), "Mes pasado")

    def test_resumen_usa_finanzas(self):
        from tablero import kpis

        gasto = Gasto(fecha=self.hoy, categoria="SERVICIOS", detalle="Luz", valor=140000)
        gasto.registrar_autor(self.admin)
        gasto.save()
        numeros = kpis.en_numeros([], self.hoy.replace(day=1), self.hoy)
        self.assertEqual((numeros["gastos"], numeros["utilidad"]), (140000, -140000))


class HallazgosDeRevisionTests(BaseFinanzas):
    def test_no_descuenta_un_anticipo_posterior(self):
        noviembre = self.hoy.replace(day=1) - timedelta(days=1)
        salario = self.pago(self.luis, "SALARIO", 160000, noviembre)
        self.pago(self.luis, "ANTICIPO", 50000)
        # Editar solo la nota del salario viejo no le descuenta el anticipo nuevo.
        anterior = servicios.datos_clave(salario)
        salario.nota = "corregida"
        servicios.guardar_pago(salario, self.admin, anterior)
        self.assertEqual(salario.descuento_anticipos, 0)
        # Ni siquiera si cambia el valor: el anticipo es de después.
        anterior = servicios.datos_clave(salario)
        salario.valor = 170000
        servicios.guardar_pago(salario, self.admin, anterior)
        self.assertEqual(salario.descuento_anticipos, 0)

    def test_editar_y_eliminar_conservan_el_mes(self):
        self.client.force_login(self.admin)
        noviembre = self.hoy.replace(day=1) - timedelta(days=1)
        gasto = Gasto(fecha=noviembre, categoria="OTRO", detalle="Aseo viejo", valor=5000)
        gasto.registrar_autor(self.admin)
        gasto.save()
        respuesta = self.client.get(reverse("gasto_editar", args=[gasto.pk]))
        self.assertEqual(respuesta.context["volver"], f"{reverse('gastos')}?mes={noviembre:%Y-%m}")
        self.assertContains(respuesta, "Aseo viejo")
        respuesta = self.client.post(reverse("gasto_eliminar", args=[gasto.pk]))
        self.assertRedirects(respuesta, f"{reverse('gastos')}?mes={noviembre:%Y-%m}")

    def test_buscar_por_segundo_nombre(self):
        fernando = crear_empleado(self.admin, "Luis")
        Empleado.objects.filter(pk=fernando.pk).update(segundo_nombre="Fernando")
        self.pago(fernando, "SALARIO", 100000)
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse("nomina"), {"q": "Luis Fernando"})
        self.assertEqual(len(respuesta.context["objetos"]), 1)

    def test_barras_no_mezclan_homonimos(self):
        otro = crear_empleado(self.admin, "Luis")
        self.pago(self.luis, "SALARIO", 160000)
        self.pago(otro, "SALARIO", 160000)
        self.client.force_login(self.admin)
        filas = self.client.get(reverse("nomina")).context["por_empleado"]
        self.assertEqual([f["valor"] for f in filas], [160000, 160000])
