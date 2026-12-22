"""Compras y gastos por pagar: estado, fecha límite opcional, pago total y aviso en el Resumen."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.tests.utils import crear_usuario
from finanzas.models import Compra, Gasto, Proveedor
from finanzas.totales import facturas_por_pagar, totales_entre
from tablero import kpis
from tablero.views import urls_alertas
from usuarios.models import Usuario

R = Usuario.Rol


class FacturasPorPagarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(R.ADMIN)
        cls.gestion = crear_usuario(R.GESTION)
        cls.hoy = timezone.localdate()
        cls.molinos = Proveedor(nombre="Molinos de Prueba")
        cls.molinos.registrar_autor(cls.admin)
        cls.molinos.save()

    def setUp(self):
        self.client.force_login(self.admin)

    def compra(self, valor=140000, pagada=False, limite=None, fecha=None, detalle="Maíz amarillo"):
        compra = Compra(
            proveedor=self.molinos, detalle=detalle, valor=valor, fecha=fecha or self.hoy, pagada=pagada,
            fecha_limite=limite, medio_pago="EFECTIVO" if pagada else "", fecha_pago=(fecha or self.hoy) if pagada else None,
        )
        compra.registrar_autor(self.admin)
        compra.save()
        return compra

    def datos_compra(self, **extra):
        return {"fecha": self.hoy.isoformat(), "proveedor": self.molinos.pk, "detalle": "Maíz", "valor": "140.000", **extra}

    # ── Formulario ──

    def test_pagada_por_defecto_con_medio_y_fecha_de_pago(self):
        self.assertContains(self.client.get(reverse("compras") + "?nuevo=1"), "Ya está pagada")
        sin_medio = self.client.post(reverse("compras"), self.datos_compra(pagada="on"))
        self.assertContains(sin_medio, "Elige el medio de pago")
        self.client.post(reverse("compras"), self.datos_compra(pagada="on", medio_pago="TRANSFERENCIA"))
        compra = Compra.objects.get()
        self.assertEqual((compra.pagada, compra.fecha_pago, compra.medio_pago), (True, self.hoy, "TRANSFERENCIA"))
        self.assertEqual(compra.estado_pago, Compra.PAGADA)

    def test_por_pagar_sin_medio_y_con_fecha_limite_opcional(self):
        self.client.post(reverse("compras"), self.datos_compra(medio_pago="EFECTIVO"))
        sin_limite = Compra.objects.get()
        self.assertEqual((sin_limite.pagada, sin_limite.medio_pago, sin_limite.fecha_pago), (False, "", None))
        self.assertEqual(sin_limite.texto_vencimiento, "Sin fecha límite")
        antes = self.client.post(reverse("compras"), self.datos_compra(fecha_limite=(self.hoy - timedelta(days=1)).isoformat()))
        self.assertContains(antes, "no puede ser anterior a la fecha de la factura")
        self.client.post(reverse("compras"), self.datos_compra(fecha_limite=(self.hoy + timedelta(days=5)).isoformat()))
        con_limite = Compra.objects.latest("pk")
        self.assertEqual((con_limite.dias_para_vencer(), con_limite.texto_vencimiento), (5, "Faltan 5 días"))
        self.assertEqual(con_limite.medio_pago, "")  # sin radio enviado no queda el «Efectivo» por defecto
        # Pagarla editándola la deja pagada hoy.
        self.client.post(reverse("compra_editar", args=[con_limite.pk]), self.datos_compra(pagada="on", medio_pago="EFECTIVO"))
        con_limite.refresh_from_db()
        self.assertEqual((con_limite.pagada, con_limite.fecha_pago), (True, self.hoy))

    def test_corregir_la_fecha_de_una_pagada_mueve_el_pago(self):
        self.client.post(reverse("compras"), self.datos_compra(fecha=(self.hoy - timedelta(days=5)).isoformat(), pagada="on", medio_pago="EFECTIVO"))
        compra = Compra.objects.get()
        self.assertEqual(compra.fecha_pago, self.hoy - timedelta(days=5))
        self.client.post(reverse("compra_editar", args=[compra.pk]), self.datos_compra(fecha=(self.hoy - timedelta(days=2)).isoformat(), pagada="on", medio_pago="EFECTIVO"))
        compra.refresh_from_db()
        self.assertEqual(compra.fecha_pago, self.hoy - timedelta(days=2))

    def test_textos_de_vencimiento(self):
        casos = {-2: "Vencida hace 2 días", -1: "Vencida hace 1 día", 0: "Vence hoy", 1: "Vence mañana", 9: "Faltan 9 días"}
        for dias, texto in casos.items():
            compra = Compra(fecha=self.hoy - timedelta(days=10), pagada=False, fecha_limite=self.hoy + timedelta(days=dias))
            self.assertEqual(compra.texto_vencimiento, texto)
        self.assertEqual(Compra(pagada=False, fecha_limite=self.hoy - timedelta(days=1)).estado_pago, Compra.VENCIDA)
        self.assertEqual(Compra(pagada=True, fecha_limite=self.hoy - timedelta(days=1)).texto_vencimiento, "")

    def test_nomina_sigue_exigiendo_medio(self):
        from finanzas.forms import PagoNominaForm

        form = PagoNominaForm({"concepto": "SALARIO", "fecha": self.hoy, "valor": "100.000"})
        form.is_valid()
        self.assertIn("medio_pago", form.errors)

    # ── Listas ──

    def test_lista_por_pagar_de_todos_los_meses(self):
        vieja = self.compra(fecha=self.hoy - timedelta(days=60), limite=self.hoy - timedelta(days=3), detalle="Maíz viejo")
        self.compra(valor=50000, limite=self.hoy + timedelta(days=2), detalle="Maíz nuevo")
        self.compra(valor=99000, pagada=True, detalle="Sal pagada")
        pagina = self.client.get(reverse("compras"))
        self.assertContains(pagina, "POR PAGAR")
        self.assertContains(pagina, "$190.000")
        self.assertContains(pagina, "1 vencida")
        por_pagar = self.client.get(reverse("compras"), {"estado": "por_pagar"})
        self.assertContains(por_pagar, "Maíz viejo")
        self.assertContains(por_pagar, "Vencida hace 3 días")
        self.assertNotContains(por_pagar, "Sal pagada")
        self.assertContains(por_pagar, reverse("compra_pagar", args=[vieja.pk]))
        self.assertLess(por_pagar.content.decode().index("Maíz viejo"), por_pagar.content.decode().index("Maíz nuevo"))

    def test_gastos_tambien_quedan_por_pagar(self):
        self.client.post(reverse("gastos"), {
            "fecha": self.hoy.isoformat(), "categoria": "SERVICIOS", "detalle": "Energía", "valor": "80.000",
            "fecha_limite": (self.hoy + timedelta(days=1)).isoformat(),
        })
        gasto = Gasto.objects.get()
        self.assertEqual((gasto.pagada, gasto.texto_vencimiento), (False, "Vence mañana"))
        self.assertContains(self.client.get(reverse("gastos"), {"estado": "por_pagar"}), "Energía")

    # ── Registrar pago ──

    def test_registrar_pago_total(self):
        compra = self.compra(fecha=self.hoy - timedelta(days=5), limite=self.hoy)
        url = reverse("compra_pagar", args=[compra.pk])
        self.assertContains(self.client.get(url), "Valor a pagar")
        futuro = self.client.post(url, {"fecha_pago": (self.hoy + timedelta(days=1)).isoformat(), "medio_pago": "EFECTIVO"})
        self.assertContains(futuro, "no puede ser futura")
        antes = self.client.post(url, {"fecha_pago": (self.hoy - timedelta(days=6)).isoformat(), "medio_pago": "EFECTIVO"})
        self.assertContains(antes, "anterior a la fecha de la factura")
        self.assertContains(self.client.post(url, {"fecha_pago": self.hoy.isoformat()}), "Elige el medio de pago")
        volver = f"{reverse('compras')}?estado=por_pagar"
        respuesta = self.client.post(url, {"fecha_pago": (self.hoy - timedelta(days=1)).isoformat(), "medio_pago": "TRANSFERENCIA", "volver": volver})
        self.assertRedirects(respuesta, volver, fetch_redirect_response=False)
        compra.refresh_from_db()
        self.assertEqual((compra.pagada, compra.fecha_pago, compra.medio_pago), (True, self.hoy - timedelta(days=1), "TRANSFERENCIA"))
        self.assertEqual(compra.history.first().history_change_reason, "Pago registrado")
        otra_vez = self.client.post(url, {"fecha_pago": self.hoy.isoformat(), "medio_pago": "EFECTIVO"})
        self.assertContains(otra_vez, "ya estaba pagada")

    def test_solo_admins_registran_pagos(self):
        compra = self.compra()
        self.client.force_login(self.gestion)
        self.assertEqual(self.client.get(reverse("compra_pagar", args=[compra.pk])).status_code, 403)

    # ── Utilidad y Resumen ──

    def test_cuenta_en_la_utilidad_desde_la_fecha_de_la_factura(self):
        self.compra(valor=140000)
        self.assertEqual(totales_entre(self.hoy, self.hoy)["compras"], 140000)

    def test_resumen_muestra_facturas_y_alertas(self):
        self.compra(valor=140000, fecha=self.hoy - timedelta(days=10), limite=self.hoy - timedelta(days=2), detalle="Maíz vencido")
        self.compra(valor=60000, limite=self.hoy + timedelta(days=3), detalle="Maíz pronto")
        self.compra(valor=30000, limite=self.hoy + timedelta(days=10), detalle="Maíz lejos")
        self.compra(valor=20000, detalle="Sin límite")
        datos = facturas_por_pagar(self.hoy)
        self.assertEqual((datos["total"], datos["n"], datos["vencidas_n"], datos["vencidas_total"], datos["pronto_n"]), (250000, 4, 1, 140000, 1))
        self.assertEqual([f["factura"].detalle for f in datos["lista"]], ["Maíz vencido", "Maíz pronto", "Maíz lejos", "Sin límite"])
        alertas = {a.titulo: a for a in kpis.para_atender(self.hoy, urls_alertas())}
        vencida = alertas["Compra de Molinos de Prueba: vencida hace 2 días"]
        self.assertEqual((vencida.nivel, vencida.url), ("critica", f"{reverse('compras')}?estado=por_pagar"))
        self.assertEqual(alertas["Compra de Molinos de Prueba: faltan 3 días"].nivel, "aviso")
        self.assertFalse(any("faltan 10" in titulo for titulo in alertas))
        pagina = self.client.get(reverse("resumen"))
        self.assertContains(pagina, "Facturas por pagar")
        self.assertContains(pagina, "$250.000")
        self.assertContains(pagina, "Vencida hace 2 días")
        self.assertContains(pagina, "Sin fecha límite")
