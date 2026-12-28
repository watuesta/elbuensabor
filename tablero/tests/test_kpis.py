from datetime import date, time, timedelta
from decimal import Decimal
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Producto
from core.tests.utils import crear_usuario
from operacion import entregas, servicios
from operacion.models import CuentaDia, Pedido, Recepcion
from operacion.tests.utils import crear_empleado, crear_producto
from personas.models import Cliente
from tablero import kpis
from tablero.views import urls_alertas
from usuarios.models import Usuario

R = Usuario.Rol


class FuncionesTests(SimpleTestCase):
    def test_utilidad_estimada_del_mockup(self):
        # Diciembre del mockup: 3.477.400 − 695.480 − 1.450.000 − 620.000 − 310.000 = 401.920
        self.assertEqual(kpis.utilidad_estimada(3477400, 695480, 1450000, 620000, 310000), 401920)

    def test_rangos_en_el_borde(self):
        sabado = date(2026, 12, 19)
        self.assertEqual(kpis.rango_periodo("hoy", sabado), (sabado, sabado))
        self.assertEqual(kpis.rango_periodo("semana", sabado), (date(2026, 12, 14), sabado))  # lunes
        self.assertEqual(kpis.rango_periodo("mes", sabado), (date(2026, 12, 1), sabado))
        lunes, primero = date(2026, 12, 14), date(2027, 1, 1)
        self.assertEqual(kpis.rango_periodo("semana", lunes), (lunes, lunes))
        self.assertEqual(kpis.rango_periodo("mes", primero), (primero, primero))
        self.assertEqual(kpis.rango_periodo("semana", primero), (date(2026, 12, 28), primero))

    def test_escala_de_la_grafica(self):
        self.assertEqual(kpis.escala(201400), 100000)
        self.assertEqual(kpis.escala(81800), 50000)
        self.assertEqual(kpis.escala(0), 0)
        self.assertEqual(kpis.etiqueta_corta(200000), "200k")
        self.assertEqual(kpis.etiqueta_corta(1500000), "1,5M")


class KpisTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.paquete = crear_producto(cls.gestion)
        cls.masa = crear_producto(cls.gestion, "MASA AMARILLA SIN SAL KG", Producto.Tipo.MASA, 1800)
        cls.carlos = crear_empleado(cls.gestion)
        cls.juan = crear_empleado(cls.gestion, "Juan Carlos", "Prueba")
        cls.cliente = Cliente(primer_nombre="Cliente", primer_apellido="Uno")
        cls.cliente.registrar_autor(cls.gestion)
        cls.cliente.save()
        cls.hoy = timezone.localdate()

    def despachar(self, empleado, lineas, fecha):
        items = [servicios.agregar_item(empleado, fecha, p, Decimal(c), self.gestion) for p, c in lineas]
        servicios.despachar(items[0].despacho, self.gestion)
        return CuentaDia.objects.get(despacho=items[0].despacho), items

    def armar_mockup(self):
        """Hoy: Carlos $127.000 y Juan Carlos $74.400 en reparto. Antier: caso B recibido hoy."""
        antier = self.hoy - timedelta(days=2)
        cuenta, (paquetes, _) = self.despachar(self.juan, [(self.paquete, 40), (self.masa, 6)], antier)
        entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("5")}, self.gestion)
        entregas.agregar_credito(cuenta, self.cliente, 20000, antier, "", self.gestion)
        entregas.recibir_cuentas([cuenta], CuentaDia.ModoComision.PAGAR_HOY, 44640, Recepcion.Medio.EFECTIVO, self.gestion)
        self.despachar(self.carlos, [(self.paquete, 50), (self.masa, 10), (self.masa, 5)], self.hoy)
        self.despachar(self.juan, [(self.paquete, 30), (self.masa, 8)], self.hoy)
        return cuenta

    def test_kpis_de_hoy(self):
        self.armar_mockup()
        k = kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)
        self.assertEqual(k["despachado"], 201400)
        self.assertEqual(k["vendedores_en_reparto"], 2)
        self.assertEqual((k["recibido"], k["cuentas_cerradas"], k["medio_recibido"]), (44640, 1, "efectivo"))
        self.assertEqual((k["por_recibir"], k["cuentas_por_recibir"], k["dias_mas_vieja"]), (201400, 2, 0))
        self.assertEqual((k["creditos"], k["clientes_con_credito"]), (20000, 1))
        self.assertEqual((k["ganancia"], k["ganancia_pagada"], k["ganancia_por_pagar"]), (16160, 16160, 0))

    def test_credito_pagado_sale_de_por_cobrar(self):
        self.armar_mockup()
        from operacion.models import Credito

        entregas.cobrar_credito(Credito.objects.get(), "EFECTIVO", self.gestion)
        self.assertEqual(kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)["creditos"], 0)

    def test_ventas_del_rango_restan_devoluciones(self):
        self.armar_mockup()
        ventas = kpis.ventas_entre(self.hoy - timedelta(days=2), self.hoy)
        self.assertEqual(sum(v.vendido for v in ventas), 80800 + 127000 + 74400)
        numeros = kpis.en_numeros(ventas, self.hoy - timedelta(days=2), self.hoy)
        # Comisión: 16.160 (foto de la cuenta cerrada) + 25.400 + 14.880 con el % actual.
        self.assertEqual(numeros["ganancia"], 16160 + 25400 + 14880)
        self.assertEqual(numeros["utilidad"], numeros["ventas"] - numeros["ganancia"])
        self.assertEqual(numeros["porcentaje"], Decimal("20"))

    def test_top_3_de_mas_vendidos(self):
        nombres = {"UNO": 50000, "DOS": 30000, "TRES": 30000, "CUATRO": 1000}
        for nombre, valor in nombres.items():
            self.despachar(self.juan if nombre == "UNO" else crear_empleado(self.gestion, nombre), [(crear_producto(self.gestion, nombre, costo=valor), 1)], self.hoy)
        top = kpis.que_se_vende(kpis.ventas_entre(self.hoy, self.hoy))["mas_vendidos"]
        self.assertEqual([(f["producto"].nombre, f["valor"]) for f in top], [("UNO", 50000), ("DOS", 30000), ("TRES", 30000)])
        self.assertEqual(top[0]["porcentaje"], 45)  # 50.000 de 111.000
        self.client.force_login(crear_usuario(R.ADMIN))
        self.assertContains(self.client.get(reverse("resumen")), "Los 3 productos más vendidos")
        self.assertEqual(kpis.que_se_vende([])["mas_vendidos"], [])

    def test_porcentaje_cerrado_no_cambia_el_resumen(self):
        cuenta = self.armar_mockup()
        from personas.models import Empleado

        Empleado.objects.filter(pk=self.juan.pk).update(porcentaje_ganancia=Decimal("50"))
        ventas = [v for v in kpis.ventas_entre(cuenta.fecha, cuenta.fecha)]
        self.assertEqual(ventas[0].comision, 16160)

    def test_que_se_vende_y_devoluciones(self):
        self.armar_mockup()
        q = kpis.que_se_vende(kpis.ventas_entre(self.hoy - timedelta(days=2), self.hoy))
        arepas = next(t for t in q["tipos"] if t["clave"] == "AREPAS")
        self.assertEqual(arepas["valor"], 70000 + 100000 + 60000)
        self.assertEqual(q["mas_vendidos"][0]["producto"], self.paquete)
        # 10.000 devueltos de 292.200 despachados = 3,4 %
        self.assertEqual(q["devoluciones"], 3.4)

    def test_grafica_marca_hoy_y_festivos(self):
        self.armar_mockup()
        hoy = self.hoy
        desde = hoy.replace(day=1)
        grafica = kpis.barras_por_dia(kpis.ventas_entre(desde, hoy), desde, hoy, hoy)
        barra_hoy = grafica["barras"][-1]
        self.assertTrue(barra_hoy["es_hoy"])
        self.assertEqual(barra_hoy["valor"], 201400)
        self.assertEqual(len(grafica["barras"]), hoy.day)

    def test_grafica_de_diciembre_con_festivo(self):
        grafica = kpis.barras_por_dia([], date(2026, 12, 1), date(2026, 12, 19), date(2026, 12, 19))
        festivos = [b["fecha"] for b in grafica["barras"] if b["festivo"]]
        self.assertEqual(festivos, [date(2026, 12, 8)])
        self.assertEqual(grafica["promedio"], 0)

    def test_para_atender(self):
        self.armar_mockup()
        ayer = self.hoy - timedelta(days=1)
        self.despachar(self.juan, [(self.paquete, 1)], ayer)  # Juan Carlos: ayer y hoy sin entregar
        pedido = Pedido(
            producto=self.masa, cantidad=Decimal("3"), fecha_entrega=self.hoy + timedelta(days=1),
            hora_entrega=time(7, 30), cliente=self.cliente, empleado=self.juan,
        )
        pedido.registrar_autor(self.gestion)
        pedido.save()
        crear_producto(self.gestion, "MASA BLANCA POR KG", Producto.Tipo.MASA, None)
        titulos = [a.titulo for a in kpis.para_atender(self.hoy, urls_alertas())]
        self.assertIn("Juan Carlos lleva 2 días sin entregar cuentas", titulos)
        self.assertIn("Crédito de Cliente Uno sin pagar", titulos)
        self.assertIn(f"Pedido {pedido.codigo} para mañana sin asignar al repartidor", titulos)
        self.assertIn("MASA BLANCA POR KG no tiene costo", titulos)

    def test_por_recibir_lleva_a_todo_lo_pendiente(self):
        self.client.force_login(crear_usuario(R.ADMIN))
        self.assertContains(self.client.get(reverse("resumen")), reverse("entregas") + "?pestana=todo")

    def test_pedido_de_manana_sin_repartidor(self):
        pedido = Pedido(
            producto=self.masa, cantidad=Decimal("3"), fecha_entrega=self.hoy + timedelta(days=1),
            hora_entrega=time(7, 30), cliente=self.cliente,
        )
        pedido.registrar_autor(self.gestion)
        pedido.save()
        detalles = [a.detalle for a in kpis.para_atender(self.hoy, urls_alertas())]
        self.assertTrue(any("Sin repartidor" in d for d in detalles))
        self.client.force_login(crear_usuario(R.ADMIN))
        self.assertContains(self.client.get(reverse("resumen")), "→ Sin repartidor")

    def test_ganancia_acumulada_y_pagada_despues(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 50)], self.hoy - timedelta(days=1))
        entregas.recibir_cuentas([cuenta], CuentaDia.ModoComision.ACUMULAR, 100000, Recepcion.Medio.EFECTIVO, self.gestion)
        k = kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)
        self.assertEqual((k["ganancia"], k["ganancia_pagada"], k["ganancia_por_pagar"]), (20000, 0, 20000))
        entregas.pagar_comision(self.carlos, 20000, self.gestion)
        k = kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)
        self.assertEqual((k["ganancia_pagada"], k["ganancia_por_pagar"]), (20000, 0))

    def test_vendedor_que_debe_sin_ventas_en_el_rango(self):
        self.despachar(self.juan, [(self.paquete, 10)], self.hoy - timedelta(days=40))
        filas = kpis.por_vendedor(kpis.ventas_entre(self.hoy, self.hoy))
        self.assertEqual([(f["empleado"], f["vendido"], f["por_recibir"]) for f in filas], [(self.juan, 0, 20000)])

    def test_festivo_con_pedidos_fuera_de_los_primeros(self):
        hoy = date(2026, 12, 19)
        for dia in (20, 21, 22, 23, 24, 25):
            pedido = Pedido(
                producto=self.masa, cantidad=Decimal("1"), fecha_entrega=date(2026, 12, dia),
                hora_entrega=time(8, 0), cliente=self.cliente, empleado=self.juan,
            )
            pedido.registrar_autor(self.gestion)
            pedido.save()
        navidad = next(e for e in kpis.proximos_pedidos(hoy) if e.get("festivo"))
        self.assertEqual(navidad["fecha"], date(2026, 12, 25))
        self.assertFalse(navidad["sin_pedidos"])


class VistaResumenTests(TestCase):
    def test_solo_admin_y_super_admin(self):
        for rol, esperado in ((R.SUPER_ADMIN, 200), (R.ADMIN, 200), (R.GESTION, 403), (R.INFO, 403)):
            with self.subTest(rol=rol):
                self.client.force_login(crear_usuario(rol))
                self.assertEqual(self.client.get(reverse("resumen")).status_code, esperado)

    def test_periodos(self):
        self.client.force_login(crear_usuario(R.ADMIN))
        for periodo, etiqueta in (("hoy", "DESPACHADO HOY"), ("semana", "DESPACHADO ESTA SEMANA"), ("mes", "DESPACHADO ESTE MES")):
            with self.subTest(periodo=periodo):
                self.assertContains(self.client.get(reverse("resumen"), {"periodo": periodo}), etiqueta)
        self.assertContains(self.client.get(reverse("resumen"), {"periodo": "raro"}), "DESPACHADO HOY")

    def test_se_refresca_solo(self):
        self.client.force_login(crear_usuario(R.ADMIN))
        self.assertContains(self.client.get(reverse("resumen")), 'hx-trigger="every 60s"')

    def test_fecha_fija_del_mockup(self):
        self.client.force_login(crear_usuario(R.ADMIN))
        with mock.patch("tablero.views.timezone.localdate", return_value=date(2026, 12, 19)):
            respuesta = self.client.get(reverse("resumen"))
        self.assertContains(respuesta, "Festivo (8 dic)")


class MesesAnterioresTests(TestCase):
    HOY = date(2027, 1, 15)

    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.admin = crear_usuario(R.ADMIN)
        cls.paquete = crear_producto(cls.gestion)
        cls.carlos = crear_empleado(cls.gestion)
        cls.juan = crear_empleado(cls.gestion, "Juan Carlos", "Prueba")

    def setUp(self):
        self.client.force_login(self.admin)
        parche = mock.patch("django.utils.timezone.localdate", return_value=self.HOY)
        parche.start()
        self.addCleanup(parche.stop)

    def despachar(self, empleado, cantidad, fecha):
        item = servicios.agregar_item(empleado, fecha, self.paquete, Decimal(cantidad), self.gestion)
        servicios.despachar(item.despacho, self.gestion)

    def ver(self, **parametros):
        return self.client.get(reverse("resumen"), parametros)

    def test_mes_completo_y_solo_sus_ventas(self):
        self.despachar(self.carlos, 10, date(2026, 12, 1))
        self.despachar(self.carlos, 5, date(2026, 12, 31))
        self.despachar(self.carlos, 7, date(2027, 1, 2))
        respuesta = self.ver(mes="2026-12")
        self.assertEqual(respuesta.context["rango"], (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(respuesta.context["kpis"]["despachado"], 30000)
        self.assertEqual(respuesta.context["numeros"]["ventas"], 30000)
        self.assertContains(respuesta, "DESPACHADO EN DICIEMBRE")
        self.assertContains(respuesta, "Del 1 al 31 de diciembre de 2026")
        self.assertContains(respuesta, reverse("compras") + "?mes=2026-12")

    def test_febrero_termina_en_su_ultimo_dia(self):
        self.assertEqual(self.ver(mes="2026-02").context["rango"], (date(2026, 2, 1), date(2026, 2, 28)))

    def test_sin_lo_que_es_a_hoy(self):
        self.despachar(self.juan, 3, date(2026, 11, 5))  # debe de noviembre
        self.despachar(self.carlos, 10, date(2026, 12, 1))
        respuesta = self.ver(mes="2026-12")
        for texto in ("POR RECIBIR", "CRÉDITOS POR COBRAR", "Para atender", "Facturas por pagar",
                      "Próximos pedidos", "por recibir", "por pagar", "hx-trigger", "En vivo"):
            with self.subTest(texto=texto):
                self.assertNotContains(respuesta, texto)
        self.assertEqual([f["empleado"] for f in respuesta.context["vendedores"]], [self.carlos])

    def test_mes_en_curso_futuro_o_invalido_es_mes(self):
        for valor in ("2027-01", "2027-05", "raro", ""):
            with self.subTest(mes=valor):
                respuesta = self.ver(mes=valor)
                self.assertContains(respuesta, "DESPACHADO ESTE MES")
                self.assertContains(respuesta, "hx-trigger")

    def test_navegacion(self):
        actual = self.ver()
        self.assertEqual((actual.context["url_mes_anterior"], actual.context["url_mes_siguiente"]), ("?mes=2026-12", ""))
        self.assertEqual(self.ver(mes="2026-12").context["url_mes_siguiente"], "?periodo=mes")
        self.assertEqual(self.ver(mes="2026-11").context["url_mes_siguiente"], "?mes=2026-12")

    def test_el_refresco_sigue_al_mes_en_curso(self):
        respuesta = self.ver(mes="2027-01")
        self.assertContains(respuesta, 'hx-get="?periodo=mes"')
        self.assertContains(respuesta, 'hx-select-oob="#en-vivo,#mes-nav"')

    def test_mes_sin_datos_y_permisos(self):
        self.assertContains(self.ver(mes="2025-03"), "No hubo ventas en este mes.")
        for usuario in (self.gestion, crear_usuario(R.INFO)):
            with self.subTest(rol=usuario.rol):
                self.client.force_login(usuario)
                self.assertEqual(self.ver(mes="2026-12").status_code, 403)
