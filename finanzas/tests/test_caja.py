from datetime import date, timedelta
from importlib import import_module

from django.apps import apps
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from core.tests.utils import crear_usuario
from finanzas import caja, servicios
from finanzas.models import AbonoCaja, MovimientoCaja, PagoNomina
from finanzas.totales import totales_entre
from tablero import kpis, reportes
from usuarios.models import Usuario

from .test_finanzas import BaseFinanzas

R = Usuario.Rol
Tipo = MovimientoCaja.Tipo
ENERO = date(2026, 1, 10)
FEBRERO = date(2026, 2, 10)
MARZO = date(2026, 3, 10)


def mes(fecha):
    return fecha.replace(day=1), fecha.replace(day=28)


class BaseCaja(BaseFinanzas):
    def movimiento(self, tipo, valor, fecha=ENERO, **campos):
        if tipo == Tipo.PRESTAMO_OTORGADO and "persona" not in campos:
            campos.setdefault("empleado", self.luis)
        else:
            campos.setdefault("persona", "Destino de prueba")
        return caja.guardar_movimiento(MovimientoCaja(tipo=tipo, valor=valor, fecha=fecha, **campos), self.admin)

    def devolver(self, movimiento, monto, fecha):
        return caja.guardar_abono(movimiento, self.admin, fecha, monto=monto, medio="BANCO")

    def abonar(self, movimiento, capital, interes=0, fecha=FEBRERO):
        return caja.guardar_abono(movimiento, self.admin, fecha, capital=capital, interes=interes, medio="EFECTIVO")

    def utilidad(self, fecha):
        return kpis.en_numeros([], *mes(fecha))["utilidad"]

    def fresco(self, movimiento):
        return MovimientoCaja.objects.get(pk=movimiento.pk)


class InversionTests(BaseCaja):
    def test_primero_el_capital_y_el_excedente_es_rendimiento_en_su_fecha(self):
        inversion = self.movimiento(Tipo.INVERSION, 5_000_000)
        primera = self.devolver(inversion, 3_000_000, FEBRERO)
        segunda = self.devolver(inversion, 2_050_000, MARZO)
        self.assertEqual((primera.capital, primera.extra), (3_000_000, 0))
        self.assertEqual((segunda.capital, segunda.extra), (2_000_000, 50_000))
        self.assertEqual([self.utilidad(f) for f in (ENERO, FEBRERO, MARZO)], [0, 0, 50_000])
        self.assertEqual(self.fresco(inversion).estado, "ABIERTO")  # puede seguir dando rendimiento

    def test_corregir_o_eliminar_una_devolucion_recalcula_las_demas(self):
        inversion = self.movimiento(Tipo.INVERSION, 1_000_000)
        tardia = self.devolver(inversion, 600_000, MARZO)
        temprana = self.devolver(inversion, 600_000, FEBRERO)  # se registra después, pero es anterior
        tardia.refresh_from_db()
        self.assertEqual((temprana.capital, tardia.capital, tardia.extra), (600_000, 400_000, 200_000))
        caja.guardar_abono(inversion, self.admin, FEBRERO, abono=temprana, monto=100_000, medio="BANCO")
        tardia.refresh_from_db()
        self.assertEqual((tardia.capital, tardia.extra), (600_000, 0))
        caja.eliminar_abono(temprana, self.admin)
        self.assertEqual(caja.capital_pendiente(self.fresco(inversion)), 400_000)

    def test_lo_que_no_volvio_es_perdida_al_cerrar_y_lo_recuperado_suma_despues(self):
        inversion = self.movimiento(Tipo.INVERSION, 1_000_000)
        self.devolver(inversion, 700_000, ENERO)
        caja.cerrar(inversion, FEBRERO, "No hay más", self.admin)
        self.assertEqual(self.utilidad(FEBRERO), -300_000)
        tarde = self.devolver(self.fresco(inversion), 350_000, MARZO)
        self.assertEqual((tarde.recuperado, tarde.extra), (300_000, 50_000))
        self.assertEqual((self.utilidad(FEBRERO), self.utilidad(MARZO)), (-300_000, 350_000))
        with self.assertRaisesMessage(ValidationError, "después del cierre"):
            caja.deshacer_cierre(inversion, self.admin)

    def test_deshacer_el_cierre_quita_la_perdida(self):
        inversion = self.movimiento(Tipo.INVERSION, 1_000_000)
        caja.cerrar(inversion, FEBRERO, "Error", self.admin)
        caja.deshacer_cierre(inversion, self.admin)
        self.assertEqual(self.utilidad(FEBRERO), 0)
        self.assertEqual(caja.saldos_caja()["invertido"], 1_000_000)


class AhorroTests(BaseCaja):
    def setUp(self):
        self.ahorro = self.movimiento(Tipo.AHORRO, 100_000)

    def agregar(self, monto, fecha=FEBRERO, sacar=False, abono=None):
        return caja.guardar_abono(self.ahorro, self.admin, fecha, abono=abono, monto=monto, medio="EFECTIVO", sacar=sacar)

    def saldo(self):
        return caja.saldo_ahorro(self.fresco(self.ahorro))

    def test_se_agrega_y_se_saca_sin_tocar_la_utilidad(self):
        self.agregar(50_000)
        sacado = self.agregar(30_000, MARZO, sacar=True)
        self.assertEqual((self.saldo(), sacado.total, sacado.capital, sacado.extra), (120_000, 30_000, 30_000, 0))
        self.assertEqual(caja.saldos_caja()["ahorrado"], 120_000)
        self.assertEqual([self.utilidad(f) for f in (ENERO, FEBRERO, MARZO)], [0, 0, 0])
        self.assertEqual(self.fresco(self.ahorro).estado, "")
        self.assertEqual(caja.capital_pendiente(self.fresco(self.ahorro)), 0)

    def test_no_se_saca_mas_de_lo_que_hay_ese_dia(self):
        self.agregar(50_000, MARZO)
        for monto, fecha in ((150_001, MARZO), (100_001, FEBRERO)):  # en febrero aún no estaban los $50.000
            with self.subTest(fecha=fecha), self.assertRaisesMessage(ValidationError, "quedaría en negativo"):
                self.agregar(monto, fecha, sacar=True)
        self.agregar(150_000, MARZO, sacar=True)  # el mismo día, lo agregado cuenta primero
        self.assertEqual(self.saldo(), 0)

    def test_corregir_o_eliminar_no_deja_el_bolsillo_en_negativo(self):
        agregado = self.agregar(50_000)
        sacado = self.agregar(140_000, MARZO, sacar=True)
        with self.assertRaisesMessage(ValidationError, "quedaría en negativo"):
            caja.eliminar_abono(agregado, self.admin)
        with self.assertRaisesMessage(ValidationError, "quedaría en negativo"):
            self.agregar(10_000, FEBRERO, abono=agregado)
        with self.assertRaisesMessage(ValidationError, "quedaría en negativo"):
            self.ahorro.valor = 50_000
            caja.guardar_movimiento(self.ahorro, self.admin)
        self.assertEqual(self.saldo(), 10_000)
        corregido = self.agregar(20_000, MARZO, abono=sacado)  # sigue siendo un retiro
        self.assertEqual((corregido.capital, corregido.agregado, self.saldo()), (20_000, 0, 130_000))

    def test_no_se_cierra_ni_se_elimina_con_registros(self):
        with self.assertRaisesMessage(ValidationError, "no se puede cerrar"):
            caja.cerrar(self.ahorro, FEBRERO, "x", self.admin)
        self.agregar(1_000)
        with self.assertRaisesMessage(ValidationError, "elimínalos primero"):
            caja.eliminar_movimiento(self.ahorro, self.admin)

    def test_vistas(self):
        self.client.force_login(self.admin)
        url = reverse("abono_caja", args=[self.ahorro.pk])
        hoy = timezone.localdate().isoformat()
        self.assertContains(self.client.get(url), "Agregar al ahorro")
        self.assertContains(self.client.get(url, {"sacar": "1"}), "Sacar del ahorro")
        datos = {"fecha": hoy, "monto": "50.000", "medio_pago": "EFECTIVO"}
        self.assertContains(self.client.post(url, datos, follow=True), "Ahora hay $150.000.")
        self.assertContains(self.client.post(url, {**datos, "monto": "30.000", "sacar": "1"}, follow=True), "Ahora hay $120.000.")
        self.assertContains(self.client.post(url, {**datos, "monto": "200.000", "sacar": "1"}), "quedaría en negativo")
        detalle = self.client.get(reverse("movimiento_caja", args=[self.ahorro.pk]))
        self.assertEqual([detalle.context[c] for c in ("total_ahorro", "total_agregado", "total_sacado")],
                         [120_000, 150_000, 30_000])
        self.assertNotContains(detalle, "FALTA POR VOLVER")
        lista = self.client.get(reverse("movimientos_caja"), {"tipo": "AHORRO"})  # es de enero y sale igual
        self.assertEqual([m.saldo for m in lista.context["objetos"]], [120_000])
        self.assertContains(lista, "AHORRADO")
        self.assertNotContains(lista, "AHORRADO SIN VOLVER")
        filas = reportes.movimientos_caja(timezone.localdate(), timezone.localdate(), timezone.localdate()).filas
        self.assertEqual([f[3] for f in filas], ["Agregado al ahorro", "Sacado del ahorro"])

    def test_migracion_de_los_ahorros_que_ya_habia(self):
        migracion = import_module("finanzas.migrations.0004_ahorro_bolsillo")
        rindio = self.movimiento(Tipo.AHORRO, 10_000, estado="ABIERTO")
        AbonoCaja.objects.create(movimiento=rindio, fecha=FEBRERO, capital=10_000, extra=500, creado_por=self.admin)
        MovimientoCaja.objects.filter(pk=self.ahorro.pk).update(estado="ABIERTO")
        migracion.ahorros_a_bolsillo(apps, None)
        self.assertEqual((self.fresco(self.ahorro).tipo, self.fresco(self.ahorro).estado), ("AHORRO", ""))
        self.assertEqual(self.fresco(rindio).tipo, "INVERSION")


class PrestamoTests(BaseCaja):
    def test_capital_neutro_e_interes_en_su_linea(self):
        otorgado = self.movimiento(Tipo.PRESTAMO_OTORGADO, 500_000)
        recibido = self.movimiento(Tipo.PRESTAMO_RECIBIDO, 800_000)
        self.abonar(otorgado, 200_000, 10_000)
        self.abonar(recibido, 300_000, 25_000)
        numeros = kpis.en_numeros([], *mes(FEBRERO))
        self.assertEqual((numeros["intereses_cobrados"], numeros["intereses_pagados"], numeros["utilidad"]),
                         (10_000, 25_000, -15_000))
        saldos = caja.saldos_caja()
        self.assertEqual((saldos["prestado"], saldos["debe"]), (300_000, 500_000))

    def test_se_cierra_solo_al_pagarse_y_se_reabre_si_se_borra_el_abono(self):
        prestamo = self.movimiento(Tipo.PRESTAMO_OTORGADO, 100_000)
        abono = self.abonar(prestamo, 100_000)
        self.assertEqual((self.fresco(prestamo).estado, self.fresco(prestamo).fecha_cierre), ("CERRADO", FEBRERO))
        with self.assertRaisesMessage(ValidationError, "no recibe más abonos"):
            self.abonar(self.fresco(prestamo), 1)
        caja.eliminar_abono(abono, self.admin)
        self.assertEqual(self.fresco(prestamo).estado, "ABIERTO")

    def test_el_capital_no_puede_pasar_de_lo_pendiente(self):
        prestamo = self.movimiento(Tipo.PRESTAMO_OTORGADO, 100_000)
        with self.assertRaisesMessage(ValidationError, "no puede pasar de $100.000"):
            self.abonar(prestamo, 100_001)

    def test_incobrable_es_perdida_y_el_pago_posterior_ingreso(self):
        prestamo = self.movimiento(Tipo.PRESTAMO_OTORGADO, 500_000)
        self.abonar(prestamo, 100_000, fecha=ENERO)
        with self.assertRaisesMessage(ValidationError, "motivo"):
            caja.cerrar(prestamo, FEBRERO, "  ", self.admin)
        caja.cerrar(prestamo, FEBRERO, "No va a pagar", self.admin)
        self.abonar(self.fresco(prestamo), 150_000, 5_000, MARZO)
        self.assertEqual((self.utilidad(FEBRERO), self.utilidad(MARZO)), (-400_000, 155_000))
        self.assertEqual(caja.por_recuperar(self.fresco(prestamo)), 250_000)

    def test_un_prestamo_recibido_no_se_cierra_debiendo(self):
        prestamo = self.movimiento(Tipo.PRESTAMO_RECIBIDO, 500_000)
        with self.assertRaisesMessage(ValidationError, "todavía debe"):
            caja.cerrar(prestamo, FEBRERO, "Perdonado", self.admin)

    def test_no_se_elimina_con_abonos(self):
        prestamo = self.movimiento(Tipo.PRESTAMO_OTORGADO, 500_000)
        self.abonar(prestamo, 1_000)
        with self.assertRaisesMessage(ValidationError, "elimínalos primero"):
            caja.eliminar_movimiento(prestamo, self.admin)

    def test_retiro_y_aporte_no_mueven_la_utilidad(self):
        for tipo in (Tipo.APORTE, Tipo.RETIRO):
            self.movimiento(tipo, 900_000)
        self.assertEqual(self.utilidad(ENERO), 0)


class CuotaTests(BaseCaja):
    def prestamo(self, valor=1_200_000, meses=6, interes=7, fecha=ENERO, tipo=Tipo.PRESTAMO_OTORGADO):
        return self.movimiento(tipo, valor, fecha, meses=meses, interes_mensual=interes)

    def test_interes_sobre_lo_prestado(self):
        cuotas = caja.plan_cuotas(1_200_000, 6, 7, ENERO)
        self.assertEqual([(c.capital, c.interes, c.total) for c in cuotas], [(200_000, 84_000, 284_000)] * 6)
        self.assertEqual((cuotas[0].fecha, cuotas[-1].fecha), (date(2026, 2, 10), date(2026, 7, 10)))

    def test_redondeo_fin_de_mes_y_sin_interes(self):
        cuotas = caja.plan_cuotas(100_000, 3, 0, date(2026, 1, 31))
        self.assertEqual([c.capital for c in cuotas], [33_333, 33_333, 33_334])
        self.assertEqual([c.fecha for c in cuotas], [date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)])
        self.assertEqual(caja.plan_cuotas(100_000, None, 0, ENERO), [])

    def test_estados_y_abono_parcial(self):
        prestamo = self.prestamo()
        self.abonar(prestamo, 250_000, 84_000, FEBRERO)
        cuotas = caja.cuotas_de(self.fresco(prestamo), hoy=date(2026, 3, 12))
        self.assertEqual([c.estado for c in cuotas[:4]], ["PAGADA", "VENCIDA", "PENDIENTE", "PENDIENTE"])
        self.assertTrue(cuotas[1].incompleta)
        self.assertEqual((cuotas[1].falta_capital, cuotas[1].falta_interes), (150_000, 84_000))
        self.assertEqual(caja.cuota_sugerida(self.fresco(prestamo)), (150_000, 84_000))
        proxima = caja.cuotas_de(self.fresco(prestamo), hoy=date(2026, 4, 8))[2]
        self.assertEqual((proxima.estado, proxima.dias), ("PROXIMA", 2))

    def test_pagar_antes_no_cobra_los_meses_que_no_empezaban(self):
        prestamo = self.prestamo()
        # El 5 de febrero solo ha empezado el primer mes.
        self.abonar(prestamo, 1_200_000, 84_000, date(2026, 2, 5))
        self.assertEqual(self.fresco(prestamo).estado, "CERRADO")
        cuotas = caja.cuotas_de(self.fresco(prestamo))
        self.assertEqual(sum(c.interes for c in cuotas), 84_000)

    def test_con_interes_sin_pagar_no_se_cierra_solo(self):
        prestamo = self.prestamo()
        self.abonar(prestamo, 1_200_000, 0, date(2026, 2, 5))
        self.assertEqual(self.fresco(prestamo).estado, "ABIERTO")
        self.abonar(self.fresco(prestamo), 0, 84_000, date(2026, 2, 6))
        self.assertEqual(self.fresco(prestamo).estado, "CERRADO")

    def test_para_atender(self):
        hoy = timezone.localdate()
        urls = {"movimiento": lambda m: f"/m/{m.pk}/"}

        def avisos():
            return [kpis.alerta_de_cuota(a, urls) for a in caja.avisos_de_cuotas(hoy)]

        lejos = self.prestamo(fecha=hoy)  # vence en un mes: todavía no avisa
        self.assertEqual(avisos(), [])
        primera = hoy - timedelta(days=45)  # dos cuotas vencidas y la tercera, lejos
        vencido = self.movimiento(
            Tipo.PRESTAMO_RECIBIDO, 1_200_000, primera - timedelta(days=40), persona="Banco de prueba",
            meses=6, interes_mensual=7, primera_cuota=primera,
        )
        alerta, = avisos()
        self.assertEqual(alerta.nivel, "critica")
        self.assertEqual(alerta.titulo, "Pagar 2 cuotas vencidas a Banco de prueba")
        self.assertIn("interés", alerta.detalle)
        caja.guardar_abono(vencido, self.admin, hoy, capital=1_200_000, interes=504_000, medio="BANCO")
        self.assertEqual(avisos(), [])
        caja.cerrar(lejos, hoy, "Se perdonó", self.admin)
        self.assertEqual(avisos(), [])

    def test_avisa_la_vencida_y_tambien_la_proxima(self):
        self.prestamo(meses=2)  # cuotas el 10 de febrero y el 10 de marzo
        avisos = caja.avisos_de_cuotas(date(2026, 3, 8))
        self.assertEqual([(a["vencida"], a["cuotas"][0].numero) for a in avisos], [(True, 1), (False, 2)])

    def test_un_prestamo_cerrado_no_tiene_cuotas_vencidas(self):
        prestamo = self.prestamo()
        caja.cerrar(prestamo, timezone.localdate(), "No va a pagar", self.admin)
        self.assertEqual({c.estado for c in caja.cuotas_de(self.fresco(prestamo))}, {"PENDIENTE"})

    def test_aviso_de_cuota_proxima(self):
        hoy = timezone.localdate()
        self.movimiento(
            Tipo.PRESTAMO_OTORGADO, 1_200_000, hoy - timedelta(days=20), meses=6, interes_mensual=7,
            primera_cuota=hoy + timedelta(days=3),
        )
        alerta = kpis.alerta_de_cuota(caja.avisos_de_cuotas(hoy)[0], {"movimiento": lambda m: ""})
        self.assertEqual((alerta.nivel, alerta.titulo), ("aviso", "Cobrar cuota 1 de 6 a Luis Prueba: vence en 3 días"))
        self.assertEqual(alerta.detalle, "$284.000 · capital $200.000 + interés $84.000")


class NominaTests(BaseCaja):
    def setUp(self):
        self.hoy = timezone.localdate()
        self.prestamo = self.movimiento(Tipo.PRESTAMO_OTORGADO, 100_000, self.hoy)

    def salario(self, capital=40_000, interes=0, valor=160_000):
        pago = PagoNomina(empleado=self.luis, concepto="SALARIO", valor=valor, fecha=self.hoy)
        return servicios.guardar_pago(pago, self.admin, abono=(self.prestamo, capital, interes))

    def editar(self, pago, abono=None, **campos):
        anterior = servicios.datos_clave(PagoNomina.objects.get(pk=pago.pk))
        for campo, valor in campos.items():
            setattr(pago, campo, valor)
        return servicios.guardar_pago(pago, self.admin, anterior, abono)

    def pendiente(self):
        return caja.capital_pendiente(self.fresco(self.prestamo))

    def test_el_abono_baja_el_prestamo_y_no_la_nomina(self):
        pago = self.salario(40_000, 2_000)
        self.assertEqual((pago.entregado, self.pendiente()), (118_000, 60_000))
        self.assertEqual(totales_entre(self.hoy, self.hoy)["nomina"], 160_000)
        numeros = kpis.en_numeros([], self.hoy, self.hoy)
        self.assertEqual(numeros["utilidad"], -160_000 + 2_000)

    def test_primero_el_anticipo(self):
        self.pago(self.luis, "ANTICIPO", 130_000)
        with self.assertRaisesMessage(ValidationError, "no puede pasar de $30.000"):
            self.salario(40_000)
        self.assertEqual(self.salario(30_000).entregado, 0)

    def test_editar_y_eliminar_el_pago(self):
        pago = self.salario()
        self.editar(pago, nota="solo la nota")
        self.assertEqual(self.pendiente(), 60_000)
        self.editar(pago, abono=(self.prestamo, 100_000, 0))
        self.assertEqual((self.pendiente(), self.fresco(self.prestamo).estado), (0, "CERRADO"))
        self.editar(pago, abono=(None, 0, 0))
        self.assertEqual((self.pendiente(), pago.descuento_prestamo), (100_000, 0))
        self.editar(pago, abono=(self.prestamo, 10_000, 0))
        servicios.eliminar_pago(pago, self.admin)
        self.assertEqual(self.pendiente(), 100_000)
        self.assertFalse(AbonoCaja.objects.filter(activo=True).exists())

    def test_no_abona_un_prestamo_ajeno_ni_desde_un_anticipo(self):
        for concepto, empleado, mensaje in (("SALARIO", self.rosa, "no es de este empleado"),
                                            ("ANTICIPO", self.luis, "anticipo")):
            pago = PagoNomina(empleado=empleado, concepto=concepto, valor=50_000, fecha=self.hoy)
            with self.assertRaisesMessage(ValidationError, mensaje):
                servicios.guardar_pago(pago, self.admin, abono=(self.prestamo, 1_000, 0))
        self.assertFalse(PagoNomina.objects.exists())

    def test_cambiar_de_empleado_exige_quitar_el_abono(self):
        pago = self.salario()
        with self.assertRaisesMessage(ValidationError, "no es de este empleado"):
            self.editar(pago, empleado=self.rosa)

    def test_el_abono_de_nomina_solo_se_cambia_en_nomina(self):
        self.salario()
        with self.assertRaisesMessage(ValidationError, "cámbialo en Nómina"):
            caja.eliminar_abono(AbonoCaja.objects.get(), self.admin)


class VistasCajaTests(BaseCaja):
    def setUp(self):
        self.client.force_login(self.admin)
        self.hoy = timezone.localdate()

    def datos(self, tipo, **campos):
        return {"tipo": tipo, "fecha": self.hoy.isoformat(), "valor": "1.200.000", "medio_pago": "BANCO",
                "a_quien": "EMPLEADO", **campos}

    def test_solo_admin_y_super_admin(self):
        m = self.movimiento(Tipo.PRESTAMO_OTORGADO, 100_000)
        urls = [reverse("movimientos_caja"), reverse("movimiento_caja", args=[m.pk]),
                reverse("movimiento_caja_editar", args=[m.pk]), reverse("abono_caja", args=[m.pk]),
                reverse("movimiento_caja_cerrar", args=[m.pk])]
        for rol, esperado in ((R.SUPER_ADMIN, 200), (R.ADMIN, 200), (R.GESTION, 403), (R.INFO, 403)):
            self.client.force_login(crear_usuario(rol, correo=f"otro-{rol.lower()}@ejemplo.test"))
            for url in urls:
                with self.subTest(rol=rol, url=url):
                    self.assertEqual(self.client.get(url).status_code, esperado)
            if esperado == 403:
                for nombre in ("movimiento_caja_eliminar", "movimiento_caja_deshacer"):
                    self.assertEqual(self.client.post(reverse(nombre, args=[m.pk])).status_code, 403)

    def test_registrar_prestamo_con_cuotas(self):
        datos = self.datos("PRESTAMO_OTORGADO", empleado=self.luis.pk, meses="6", interes_mensual="7", persona="se descarta")
        respuesta = self.client.post(reverse("movimientos_caja"), datos)
        m = MovimientoCaja.objects.get()
        self.assertRedirects(respuesta, reverse("movimiento_caja", args=[m.pk]))
        self.assertEqual((m.valor, m.empleado, m.persona, m.estado, m.codigo), (1_200_000, self.luis, "", "ABIERTO", f"MC-{1000 + m.pk}"))
        self.assertContains(self.client.get(reverse("movimiento_caja", args=[m.pk])), "$284.000")

    def test_validaciones_del_formulario(self):
        casos = [
            (self.datos("INVERSION"), "Escribe el destino"),
            (self.datos("PRESTAMO_OTORGADO"), "Elige el empleado"),
            (self.datos("PRESTAMO_RECIBIDO", persona="Banco", interes_mensual="2"), "a cuántos meses"),
            (self.datos("APORTE", fecha=(self.hoy + timedelta(days=1)).isoformat()), "no puede ser futura"),
        ]
        for datos, mensaje in casos:
            with self.subTest(mensaje=mensaje):
                self.assertContains(self.client.post(reverse("movimientos_caja"), datos), mensaje)
        self.assertFalse(MovimientoCaja.objects.exists())

    def test_abonar_y_cerrar_desde_los_popups(self):
        m = self.movimiento(Tipo.PRESTAMO_OTORGADO, 100_000, self.hoy)
        abono = {"fecha": self.hoy.isoformat(), "capital": "40.000", "interes": "", "medio_pago": "EFECTIVO"}
        self.assertRedirects(self.client.post(reverse("abono_caja", args=[m.pk]), abono), reverse("movimiento_caja", args=[m.pk]))
        cierre = {"fecha": self.hoy.isoformat(), "motivo": "No paga"}
        self.client.post(reverse("movimiento_caja_cerrar", args=[m.pk]), cierre)
        self.assertEqual(self.fresco(m).perdida, 60_000)
        self.assertContains(self.client.get(reverse("movimiento_caja", args=[m.pk])), "No paga")
        lista = self.client.get(reverse("movimientos_caja"))
        self.assertNotContains(lista, reverse("movimiento_caja_editar", args=[m.pk]))
        self.assertNotContains(lista, reverse("movimiento_caja_eliminar", args=[m.pk]))

    def test_filtros_y_sugerencias(self):
        self.movimiento(Tipo.RETIRO, 1_000, ENERO, persona="Retiro viejo")
        self.movimiento(Tipo.INVERSION, 2_000, ENERO, persona="Fondo viejo")
        url = reverse("movimientos_caja")
        self.assertNotContains(self.client.get(url), "Retiro viejo")
        self.assertContains(self.client.get(url, {"mes": "2026-01"}), "Retiro viejo")
        abiertos = self.client.get(url, {"estado": "ABIERTO"})
        self.assertEqual([m.persona for m in abiertos.context["objetos"]], ["Fondo viejo"])
        rango = self.client.get(url, {"desde": "2026-01-01", "hasta": "2026-01-31", "tipo": "RETIRO"})
        self.assertEqual([m.persona for m in rango.context["objetos"]], ["Retiro viejo"])
        sugeridos = self.client.get(url, {"mes": "2026-01", "sugerencias": "1", "q": "fondo"}).json()
        self.assertEqual([r["texto"] for r in sugeridos["resultados"]], ["Fondo viejo"])

    def test_nomina_con_abono_desde_la_vista(self):
        m = self.movimiento(Tipo.PRESTAMO_OTORGADO, 100_000, self.hoy)
        popup = self.client.get(reverse("nomina"), {"nuevo": "1"})
        self.assertEqual(popup.context["prestamos_empleados"][self.luis.pk][0]["saldo"], 100_000)
        datos = {"empleado": self.luis.pk, "concepto": "SALARIO", "fecha": self.hoy.isoformat(), "valor": "160.000",
                 "medio_pago": "EFECTIVO", "abono_capital": "40.000"}
        respuesta = self.client.post(reverse("nomina"), datos, follow=True)
        self.assertContains(respuesta, "recibe $120.000")
        self.assertEqual(caja.capital_pendiente(self.fresco(m)), 60_000)
        pago = PagoNomina.objects.get()
        editar = self.client.get(reverse("pago_editar", args=[pago.pk]))
        self.assertEqual(editar.context["prestamos_empleados"][self.luis.pk][0]["saldo"], 100_000)

    def test_resumen_y_reportes(self):
        inversion = self.movimiento(Tipo.INVERSION, 1_000_000, self.hoy)
        self.devolver(inversion, 1_050_000, self.hoy)
        resumen = self.client.get(reverse("resumen"), {"periodo": "mes"})
        self.assertContains(resumen, "Rendimientos")
        self.assertContains(resumen, "Plata por fuera y deudas")
        estado = reportes.estado_de_resultados(self.hoy, self.hoy, self.hoy)
        self.assertEqual(estado.totales[1], 50_000)
        self.assertIn(["Rendimientos de inversiones", 50_000], estado.filas)
        movimientos = reportes.movimientos_caja(self.hoy, self.hoy, self.hoy)
        self.assertEqual([f[3] for f in movimientos.filas], ["Registro", "Devolución"])
        self.assertContains(self.client.get(reverse("reportes"), {"reporte": "caja"}), "Movimientos de caja")

    def test_sin_movimientos_el_estado_de_resultados_no_cambia(self):
        filas = reportes.estado_de_resultados(self.hoy, self.hoy, self.hoy).filas
        self.assertEqual(len(filas), 7)
