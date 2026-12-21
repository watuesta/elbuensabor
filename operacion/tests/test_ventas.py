from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Producto
from core.tests.utils import crear_usuario
from operacion import entregas, servicios, ventas
from operacion.models import ComisionMovimiento, Venta
from personas.models import Empleado
from tablero import kpis
from usuarios.models import Usuario

from .utils import crear_empleado, crear_producto

R = Usuario.Rol


class ReglasDeVentaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)  # 20 %
        cls.paquete = crear_producto(cls.gestion)  # $2.000
        cls.masa = crear_producto(cls.gestion, "MASA AMARILLA SIN SAL KG", Producto.Tipo.MASA, 1800)
        cls.hoy = timezone.localdate()

    def vender(self, vendedor=None, lineas=None, medio="EFECTIVO", fecha=None):
        lineas = lineas or [(self.paquete, Decimal("10")), (self.masa, Decimal("2.5"))]
        return ventas.registrar_venta(fecha or self.hoy, vendedor, None, medio, lineas, self.gestion)

    def test_venta_de_repartidor_suma_a_su_ganancia_acumulada(self):
        venta = self.vender(self.carlos)
        self.assertEqual(venta.total, 20000 + 4500)
        self.assertEqual(venta.porcentaje_aplicado, Decimal("20"))
        self.assertEqual(venta.comision, 4900)
        self.assertEqual([i.precio_unitario for i in venta.items.all()], [2000, 1800])
        self.assertEqual(entregas.saldo_comision(self.carlos), 4900)
        movimiento = ComisionMovimiento.objects.get()
        self.assertEqual((movimiento.venta, movimiento.tipo, movimiento.cuenta), (venta, "CAUSADA", None))

    def test_venta_directa_sin_comision(self):
        venta = self.vender()
        self.assertEqual((venta.vendedor, venta.comision, venta.creado_por), (None, 0, self.gestion))
        self.assertFalse(ComisionMovimiento.objects.exists())

    def test_cambiar_el_precio_no_altera_la_venta(self):
        venta = self.vender(self.carlos)
        self.paquete.costo_unitario = 9999
        self.paquete.save()
        venta.refresh_from_db()
        self.assertEqual(venta.total, 24500)

    def test_validaciones(self):
        produccion = crear_empleado(self.gestion, "Ana")
        produccion.tipo = Empleado.Tipo.PRODUCCION
        produccion.save()
        sin_costo = crear_producto(self.gestion, "NUEVO", costo=None)
        casos = {
            "medio": lambda: self.vender(medio="MIXTO"),
            "producción": lambda: self.vender(produccion),
            "sin costo": lambda: self.vender(lineas=[(sin_costo, Decimal("1"))]),
            "futura": lambda: self.vender(fecha=self.hoy + timedelta(days=1)),
            "vacía": lambda: ventas.registrar_venta(self.hoy, None, None, "EFECTIVO", [], self.gestion),
        }
        for nombre, accion in casos.items():
            with self.subTest(nombre), self.assertRaises(ValidationError):
                accion()
        self.assertFalse(Venta.objects.exists())

    def test_anular_quita_la_ganancia(self):
        venta = self.vender(self.carlos)
        with self.assertRaises(ValidationError):
            ventas.anular_venta(venta, "  ", self.gestion)  # el motivo es obligatorio
        ventas.anular_venta(venta, "Se registró dos veces", self.gestion)
        venta.refresh_from_db()
        self.assertFalse(venta.activo)
        self.assertEqual((venta.anulada_por, venta.motivo_anulacion), (self.gestion, "Se registró dos veces"))
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)
        # Lo causado no se borra: queda reversado en el libro.
        self.assertEqual(sorted(venta.comisiones.values_list("tipo", "valor")), [("CAUSADA", 4900), ("REVERSADA", 4900)])
        self.assertEqual(venta.history.first().history_change_reason, "Se registró dos veces")
        with self.assertRaises(ValidationError):
            ventas.anular_venta(venta, "otra vez", self.gestion)

    def test_no_anula_si_la_ganancia_ya_se_pago(self):
        venta = self.vender(self.carlos)
        entregas.pagar_comision(self.carlos, 4900, self.gestion)
        with self.assertRaises(ValidationError):
            ventas.anular_venta(venta, "error", self.gestion)
        self.assertTrue(Venta.objects.get().activo)


class VentasEnElResumenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)
        cls.paquete = crear_producto(cls.gestion)
        cls.hoy = timezone.localdate()
        # Despacho de Carlos: $100.000, cuenta recibida sin devoluciones.
        item = servicios.agregar_item(cls.carlos, cls.hoy, cls.paquete, Decimal("50"), cls.gestion)
        servicios.despachar(item.despacho, cls.gestion)
        entregas.recibir_cuentas([item.despacho.cuenta], "ACUMULAR", 100000, "EFECTIVO", cls.gestion)
        # Venta extra de Carlos ($20.000 → $4.000 de ganancia) y una directa ($10.000).
        ventas.registrar_venta(cls.hoy, cls.carlos, None, "EFECTIVO", [(cls.paquete, Decimal("10"))], cls.gestion)
        ventas.registrar_venta(cls.hoy, None, None, "TRANSFERENCIA", [(cls.paquete, Decimal("5"))], cls.gestion)
        anulada = ventas.registrar_venta(cls.hoy, None, None, "EFECTIVO", [(cls.paquete, Decimal("100"))], cls.gestion)
        ventas.anular_venta(anulada, "prueba", cls.gestion)

    def test_numeros_del_mes(self):
        lista = kpis.ventas_entre(self.hoy, self.hoy)
        numeros = kpis.en_numeros(lista, self.hoy, self.hoy)
        self.assertEqual(numeros["ventas"], 130000)
        self.assertEqual(numeros["ganancia"], 20000 + 4000)
        self.assertEqual(numeros["utilidad"], 130000 - 24000)
        self.assertEqual(numeros["porcentaje"], Decimal("20"))

    def test_fila_de_kpis(self):
        fila = kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)
        self.assertEqual(fila["recibido"], 100000 + 20000 + 10000)
        self.assertEqual(fila["ventas_genericas"], 2)
        self.assertEqual(fila["medio_recibido"], "varios medios")
        self.assertEqual(fila["ganancia"], 24000)

    def test_por_vendedor_y_por_dia(self):
        lista = kpis.ventas_entre(self.hoy, self.hoy)
        filas = {f["empleado"]: f["vendido"] for f in kpis.por_vendedor(lista)}
        self.assertEqual(filas, {self.carlos: 120000, None: 10000})
        grafica = kpis.barras_por_dia(lista, self.hoy, self.hoy, self.hoy)
        self.assertEqual(grafica["barras"][0]["valor"], 130000)
        self.assertEqual(kpis.que_se_vende(lista)["total"], 130000)

    def test_devoluciones_solo_sobre_lo_despachado(self):
        # Sin devoluciones en el despacho: las ventas genéricas no cambian el porcentaje.
        self.assertEqual(kpis.que_se_vende(kpis.ventas_entre(self.hoy, self.hoy))["devoluciones"], 0)

    def test_venta_con_fecha_atrasada_cuenta_su_ganancia_en_su_periodo(self):
        ayer = self.hoy - timedelta(days=1)
        ventas.registrar_venta(ayer, self.carlos, None, "EFECTIVO", [(self.paquete, Decimal("5"))], self.gestion)
        self.assertEqual(kpis.kpis_periodo(ayer, ayer, self.hoy)["ganancia"], 2000)
        self.assertEqual(kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)["ganancia"], 24000)

    def test_resumen_muestra_ventas_directas(self):
        self.client.force_login(crear_usuario(R.ADMIN))
        self.assertContains(self.client.get(reverse("resumen")), "Ventas directas")


class VistaVentasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)
        cls.paquete = crear_producto(cls.gestion)

    def setUp(self):
        self.client.force_login(self.gestion)

    def test_registrar_desde_el_popup(self):
        self.assertContains(self.client.get(reverse("venta_nueva"), HTTP_HX_REQUEST="true"), "Nueva venta")
        respuesta = self.client.post(
            reverse("venta_nueva"),
            {"vendedor": self.carlos.pk, "fecha": timezone.localdate().isoformat(), "producto": [self.paquete.pk],
             "cantidad": ["3"], "medio_pago": "EFECTIVO", "cliente": "", "nota": "en la fábrica"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(respuesta["HX-Redirect"], reverse("ventas"))
        venta = Venta.objects.get()
        self.assertEqual((venta.total, venta.comision, venta.nota), (6000, 1200, "en la fábrica"))
        pagina = self.client.get(reverse("ventas"))
        self.assertContains(pagina, "Carlos Prueba")
        self.assertContains(pagina, "$6.000")

    def test_error_vuelve_a_mostrar_el_popup(self):
        respuesta = self.client.post(
            reverse("venta_nueva"), {"producto": [""], "cantidad": ["1"], "medio_pago": "EFECTIVO"}, HTTP_HX_REQUEST="true"
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Elige un producto en cada fila")
        self.assertFalse(Venta.objects.exists())

    def test_ver_y_anular(self):
        venta = ventas.registrar_venta(timezone.localdate(), None, None, "EFECTIVO", [(self.paquete, Decimal("1"))], self.gestion)
        detalle = self.client.get(reverse("venta_ver", args=[venta.pk]), HTTP_HX_REQUEST="true")
        self.assertContains(detalle, "Venta directa")
        self.assertContains(detalle, "Anular esta venta")
        self.client.post(reverse("venta_anular", args=[venta.pk]), {"motivo": "error"})
        venta.refresh_from_db()
        self.assertFalse(venta.activo)
        self.assertContains(self.client.get(reverse("ventas")), "Anulada")

    def test_nombre_escrito_sin_elegir_no_es_venta_directa(self):
        datos = {"vendedor": "", "vendedor_texto": "Carlos", "producto": [self.paquete.pk], "cantidad": ["1"], "medio_pago": "EFECTIVO"}
        respuesta = self.client.post(reverse("venta_nueva"), datos, HTTP_HX_REQUEST="true")
        self.assertContains(respuesta, "Elige el vendedor de la lista")
        datos.update(vendedor_texto="", cliente_texto="Pepe")
        self.assertContains(self.client.post(reverse("venta_nueva"), datos, HTTP_HX_REQUEST="true"), "Elige el cliente de la lista")
        self.assertFalse(Venta.objects.exists())

    def test_info_no_entra(self):
        self.client.force_login(crear_usuario(R.INFO))
        self.assertEqual(self.client.get(reverse("ventas")).status_code, 403)
        self.assertEqual(self.client.post(reverse("venta_nueva"), {}).status_code, 403)


class NavegadorDeDiasTests(TestCase):
    """En reparto y Ventas se navegan por días como Entregas (‹ fecha › Hoy)."""

    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)

    def setUp(self):
        self.client.force_login(self.gestion)

    def test_ventas_no_pasa_de_hoy(self):
        hoy = timezone.localdate()
        pagina = self.client.get(reverse("ventas"))
        self.assertContains(pagina, f'href="?fecha={hoy - timedelta(days=1):%Y-%m-%d}"')
        self.assertNotContains(pagina, f'href="?fecha={hoy + timedelta(days=1):%Y-%m-%d}"')
        ayer = self.client.get(reverse("ventas"), {"fecha": (hoy - timedelta(days=1)).isoformat()})
        self.assertContains(ayer, f'href="?fecha={hoy:%Y-%m-%d}"')  # › y Hoy llevan a hoy

    def test_en_reparto_conserva_el_empleado(self):
        dia = date(2026, 12, 17)
        pagina = self.client.get(reverse("en_reparto"), {"fecha": dia.isoformat(), "empleado": self.carlos.pk})
        self.assertContains(pagina, f'href="?fecha=2026-12-16&empleado={self.carlos.pk}"')
        self.assertContains(pagina, f'href="?fecha=2026-12-18&empleado={self.carlos.pk}"')
        self.assertContains(pagina, f'<input type="hidden" name="empleado" value="{self.carlos.pk}">')

    def test_fechas_extremas_no_rompen(self):
        for url in ("ventas", "en_reparto", "entregas"):
            for fecha in ("0001-01-01", "9999-12-31"):
                with self.subTest(url=url, fecha=fecha):
                    self.assertEqual(self.client.get(reverse(url), {"fecha": fecha}).status_code, 200)
