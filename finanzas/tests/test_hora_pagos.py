"""La hora de los pagos es la del registro en la app (README, «Finanzas»)."""

from datetime import date, datetime, timedelta
from importlib import import_module

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from core.templatetags.formato import hora_registro
from finanzas import caja, servicios
from finanzas.models import Gasto, MovimientoCaja, PagoNomina

from .test_finanzas import BaseFinanzas

DIA = date(2026, 1, 10)


class HoraRegistroTests(BaseFinanzas):
    def test_mismo_dia_solo_la_hora_y_otro_dia_lo_dice(self):
        momento = timezone.make_aware(datetime(2026, 1, 10, 15, 45))
        self.assertEqual(hora_registro(momento, DIA), "3:45 p.m.")
        self.assertEqual(hora_registro(momento, DIA - timedelta(days=1)), "registrado el 10 ene, 3:45 p.m.")
        self.assertEqual(hora_registro(None, DIA), "")


class HoraDePagoDeFacturasTests(BaseFinanzas):
    def gasto(self, **campos):
        gasto = Gasto(categoria="OTRO", detalle="Prueba", valor=1_000, fecha=DIA, **campos)
        gasto.registrar_autor(self.admin)
        gasto.save()
        return gasto

    def test_se_pone_al_quedar_pagada_y_se_borra_si_vuelve_a_por_pagar(self):
        gasto = self.gasto(pagada=False, medio_pago="")
        self.assertIsNone(gasto.pago_registrado_en)
        pagado = servicios.registrar_pago(gasto, DIA, "EFECTIVO", self.admin)
        hora = pagado.pago_registrado_en
        self.assertIsNotNone(hora)
        pagado.detalle = "Corregido"
        pagado.save()
        self.assertEqual(Gasto.objects.get().pago_registrado_en, hora)  # corregir no cambia la hora
        pagado.pagada = False
        pagado.save()
        self.assertIsNone(Gasto.objects.get().pago_registrado_en)

    def test_migracion_toma_la_hora_del_historial(self):
        gasto = self.gasto(pagada=False, medio_pago="")
        servicios.registrar_pago(gasto, DIA, "EFECTIVO", self.admin)
        gasto = Gasto.objects.get()
        gasto.detalle = "Corregido después"
        gasto.save()
        pago = gasto.history.filter(pagada=True).earliest("history_date", "history_id")
        Gasto.objects.update(pago_registrado_en=None)
        import_module("finanzas.migrations.0005_hora_del_pago").horas_de_lo_ya_pagado(apps, None)
        self.assertEqual(Gasto.objects.get().pago_registrado_en, pago.history_date)


class HoraEnPantallaTests(BaseFinanzas):
    def setUp(self):
        self.client.force_login(self.admin)
        self.hoy = timezone.localdate()

    def hora(self, momento):
        return hora_registro(momento, self.hoy)

    def test_nomina_gastos_y_caja(self):
        pago = self.pago(self.luis, "SALARIO", 50_000, self.hoy)
        gasto = Gasto(categoria="OTRO", detalle="Prueba", valor=1_000, fecha=self.hoy, fecha_pago=self.hoy)
        gasto.registrar_autor(self.admin)
        gasto.save()
        ahorro = caja.guardar_movimiento(
            MovimientoCaja(tipo="AHORRO", valor=10_000, fecha=self.hoy, persona="Prueba"), self.admin
        )
        abono = caja.guardar_abono(ahorro, self.admin, self.hoy, monto=5_000, medio="EFECTIVO")
        self.assertContains(self.client.get(reverse("nomina")), self.hora(PagoNomina.objects.get(pk=pago.pk).creado_en))
        self.assertContains(self.client.get(reverse("gastos")), f"· {self.hora(gasto.pago_registrado_en)}")
        self.assertContains(self.client.get(reverse("movimientos_caja")), self.hora(ahorro.creado_en))
        self.assertContains(self.client.get(reverse("movimiento_caja", args=[ahorro.pk])), self.hora(abono.creado_en))
