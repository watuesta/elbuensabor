from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from core.tests.utils import crear_usuario
from operacion import entregas, servicios
from operacion.models import ComisionMovimiento, CuentaDia, Credito, Recepcion, Reapertura
from operacion.ventas import anular_venta, registrar_venta
from personas.models import Empleado
from tablero import kpis, reportes
from usuarios.models import Usuario

from .test_entregas import ACUMULAR, EFECTIVO, PAGAR, BaseEntregas
from .utils import crear_empleado, crear_producto

R = Usuario.Rol
HTMX = {"HTTP_HX_REQUEST": "true"}


class BaseReabrir(BaseEntregas):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.sa = crear_usuario(R.SUPER_ADMIN)
        cls.admin = crear_usuario(R.ADMIN)
        cls.ayer = cls.hoy - timedelta(days=1)

    def envejecer(self, recepcion, dias=3):
        """Como si se hubiera recibido hace unos días."""
        fecha = timezone.now() - timedelta(days=dias)
        Recepcion.objects.filter(pk=recepcion.pk).update(creado_en=fecha)
        ComisionMovimiento.objects.filter(cuenta__recepcion=recepcion).update(creado_en=fecha)
        recepcion.refresh_from_db()
        return fecha

    def numeros(self):
        k = kpis.kpis_periodo(self.hoy - timedelta(days=5), self.hoy, self.hoy)
        return {c: k[c] for c in ("recibido", "cuentas_cerradas", "ganancia", "ganancia_pagada", "ganancia_por_pagar", "por_recibir", "creditos")}

    def reabrir(self, recepcion, comentario="Faltó una devolución"):
        return entregas.reabrir_entrega(recepcion, comentario, self.sa)

    @staticmethod
    def fresca(cuenta):
        return CuentaDia.objects.select_related("despacho__empleado", "recepcion").get(pk=cuenta.pk)


class DineroAlReabrirTests(BaseReabrir):
    def test_reabrir_y_recibir_igual_deja_todo_como_estaba(self):
        for modo, monto in ((PAGAR, 44640), (ACUMULAR, 60800)):
            with self.subTest(modo=modo):
                cuenta = self.caso_b(self.hoy - timedelta(days=4 if modo == PAGAR else 3))
                recepcion = entregas.recibir_cuentas([cuenta], modo, monto, EFECTIVO, self.gestion)
                fecha = self.envejecer(recepcion)
                antes = self.numeros()
                self.reabrir(recepcion)
                self.assertEqual(self.numeros()["recibido"], antes["recibido"] - monto)
                self.assertEqual(self.numeros()["cuentas_cerradas"], antes["cuentas_cerradas"] - 1)
                self.assertEqual(self.numeros()["ganancia"], antes["ganancia"] - 16160)
                otra = entregas.recibir_cuentas([cuenta], modo, monto, EFECTIVO, self.sa)
                self.assertEqual((otra.pk, otra.creado_en, otra.creado_por), (recepcion.pk, fecha, self.gestion))
                self.assertEqual(self.numeros(), antes)

    def test_corregir_recalcula_en_la_fecha_original(self):
        cuenta, (paquetes,) = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)  # $20.000 → ganancia 4.000
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.gestion)
        fecha = self.envejecer(recepcion, 2)
        self.reabrir(recepcion)
        entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("5")}, self.sa)  # vendió la mitad
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 9000, "TRANSFERENCIA", self.sa)
        self.assertEqual((recepcion.dinero_esperado, recepcion.diferencia, recepcion.monto_transferencia), (8000, 1000, 9000))
        dia = fecha.astimezone(timezone.get_current_timezone()).date()
        k = kpis.kpis_periodo(dia, dia, self.hoy)
        self.assertEqual((k["recibido"], k["ganancia"], k["ganancia_pagada"], k["ganancia_por_pagar"]), (9000, 2000, 2000, 0))
        self.assertEqual(kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)["recibido"], 0)
        self.assertEqual(ComisionMovimiento.objects.filter(cuenta=cuenta).count(), 2)  # los mismos movimientos
        fila = reportes.cuentas_recibidas(dia, dia, self.hoy).filas[0]
        self.assertIn("Faltó una devolución", fila)

    def test_cambiar_de_pagar_hoy_a_acumular(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.gestion)
        fecha = self.envejecer(recepcion)
        self.reabrir(recepcion)
        entregas.recibir_cuentas([cuenta], ACUMULAR, 20000, EFECTIVO, self.sa)
        self.assertEqual(entregas.saldo_comision(self.carlos), 4000)
        # Y al revés: el movimiento nuevo también queda con la fecha original.
        self.reabrir(recepcion, "Sí se le pagó")
        entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.sa)
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)
        self.assertEqual({m.creado_en for m in ComisionMovimiento.objects.filter(cuenta=cuenta)}, {fecha})
        self.assertEqual(Reapertura.objects.filter(recepcion=recepcion).count(), 2)

    def test_ganancia_ya_pagada_deja_saldo_negativo_y_se_cuadra(self):
        cuenta, (paquetes,) = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], ACUMULAR, 20000, EFECTIVO, self.gestion)
        entregas.pagar_comision(self.carlos, 4000, self.gestion)
        self.assertEqual(entregas.al_reabrir(recepcion)["saldo"], -4000)
        self.reabrir(recepcion)
        self.assertEqual(entregas.saldo_comision(self.carlos), -4000)
        entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("5")}, self.sa)
        entregas.recibir_cuentas([cuenta], ACUMULAR, 10000, EFECTIVO, self.sa)
        self.assertEqual(entregas.saldo_comision(self.carlos), -2000)  # se le pagó de más: se descuenta después

    def test_conserva_el_porcentaje_aplicado(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.gestion)
        Empleado.objects.filter(pk=self.carlos.pk).update(porcentaje_ganancia=Decimal("50"))
        self.reabrir(recepcion)
        self.assertEqual(entregas.totales(self.fresca(cuenta)).comision, 4000)
        self.assertEqual(sum(v.comision for v in kpis.ventas_entre(self.ayer, self.ayer)), 4000)
        entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.sa)
        self.assertEqual(self.fresca(cuenta).comision, 4000)


class HoraAlCorregirTests(BaseReabrir):
    def test_los_pagos_muestran_la_fecha_y_hora_de_la_correccion(self):
        deuda, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer - timedelta(days=5))
        credito = entregas.agregar_credito(deuda, self.cliente, 2000, deuda.fecha, "", self.gestion)
        entregas.recibir_cuentas([deuda], PAGAR, None, EFECTIVO, self.gestion)
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, None, EFECTIVO, self.gestion, creditos=[credito.pk])
        original = self.envejecer(recepcion)
        Credito.objects.filter(pk=credito.pk).update(pagado_en=original)
        self.reabrir(recepcion)
        entregas.recibir_cuentas([self.fresca(cuenta)], PAGAR, None, EFECTIVO, self.sa, creditos=[credito.pk])

        recepcion.refresh_from_db()
        credito.refresh_from_db()
        correccion = recepcion.actualizado_en
        self.assertEqual(recepcion.creado_en, original)  # el dinero sigue contando en su fecha
        self.assertEqual(credito.momento_del_cobro, correccion)
        self.client.force_login(self.sa)
        pagos = self.client.get(reverse("entregas_estado", args=[self.carlos.pk])).context["estado_pagos"]
        self.assertEqual(pagos[0].momento, correccion)  # el corregido sube al primer lugar
        self.assertEqual(pagos[0].cuenta_id, cuenta.pk)


class CasosEspecialesTests(BaseReabrir):
    def test_varios_dias_se_reabren_y_se_reciben_juntos(self):
        uno, _ = self.despachar(self.juan, [(self.paquete, 10)], self.hoy - timedelta(days=3))
        dos, _ = self.despachar(self.juan, [(self.paquete, 5)], self.hoy - timedelta(days=2))
        recepcion = entregas.recibir_cuentas([uno, dos], PAGAR, 24000, EFECTIVO, self.gestion)
        otra, _ = self.despachar(self.juan, [(self.paquete, 1)], self.ayer)
        self.reabrir(recepcion)
        self.assertTrue(self.fresca(uno).reabierta and self.fresca(dos).reabierta)
        with self.assertRaisesMessage(ValidationError, "todos juntos"):
            entregas.recibir_cuentas([uno], PAGAR, 16000, EFECTIVO, self.sa)
        with self.assertRaisesMessage(ValidationError, "sin mezclarla"):
            entregas.recibir_cuentas([uno, dos, otra], PAGAR, 25600, EFECTIVO, self.sa)
        self.client.force_login(self.sa)
        pagina = self.client.get(reverse("entregas"), {"pestana": "todo", "cuenta": uno.pk})
        self.assertContains(pagina, "Recibir los 2 días")
        # Pasar a recibir guarda las devoluciones escritas en este día.
        item = uno.despacho.items.get()
        ida = self.client.post(reverse("entrega_devoluciones", args=[uno.pk]) + "?pestana=todo", {"a_juntos": "1", f"devuelto_{item.pk}": "2"})
        self.assertIn(f"juntos=r{recepcion.pk}", ida.url)
        item.refresh_from_db()
        self.assertEqual(item.devuelto, 2)
        entregas.guardar_devoluciones(uno, {item.pk: Decimal("0")}, self.sa)
        juntas = self.client.get(reverse("entregas"), {"pestana": "todo", "juntos": f"r{recepcion.pk}"})
        self.assertEqual([c.pk for c, _ in juntas.context["juntas"]], [uno.pk, dos.pk])
        # «Recibir juntos» del repartidor no mezcla las reabiertas, y no cuentan como días sin entregar.
        self.assertEqual([c.pk for c, _ in self.client.get(reverse("entregas"), {"juntos": self.juan.pk}).context["juntas"]], [otra.pk])
        self.assertEqual(juntas.context["alertas"], [])
        entregas.recibir_cuentas([uno, dos], PAGAR, 24000, EFECTIVO, self.sa)
        self.assertTrue(self.fresca(uno).recibida)

    def test_creditos_anteriores_vuelven_a_pendientes_y_llegan_marcados(self):
        vieja = self.caso_b(self.hoy - timedelta(days=4))
        entregas.recibir_cuentas([vieja], PAGAR, 44640, EFECTIVO, self.gestion)
        credito = Credito.objects.get()
        cuenta, _ = self.despachar(self.juan, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 36000, EFECTIVO, self.gestion, creditos=[credito.pk])
        fecha = self.envejecer(recepcion, 1)
        self.reabrir(recepcion)
        credito.refresh_from_db()
        self.assertEqual((credito.pagado, credito.cobrado_en, credito.medio_pago), (False, None, ""))
        self.client.force_login(self.sa)
        pagina = self.client.get(reverse("entregas"), {"fecha": self.ayer.isoformat(), "cuenta": cuenta.pk})
        self.assertEqual(pagina.context["cobrar"], [credito.pk])
        self.assertContains(pagina, "La vez anterior recibiste <b>$36.000</b>")
        entregas.recibir_cuentas([cuenta], PAGAR, 36000, EFECTIVO, self.sa, creditos=[credito.pk])
        credito.refresh_from_db()
        self.assertEqual((credito.pagado, credito.cobrado_en, credito.pagado_en), (True, recepcion, fecha))

    def entrega_con_credito_anterior(self):
        """Una entrega que trajo cobrado el crédito de $20.000 de otra cuenta. -> (origen, cuenta, recepción, crédito)"""
        vieja = self.caso_b(self.hoy - timedelta(days=4))
        origen = entregas.recibir_cuentas([vieja], PAGAR, 44640, EFECTIVO, self.gestion)
        credito = Credito.objects.get()
        cuenta, _ = self.despachar(self.juan, [(self.paquete, 10)], self.ayer)
        return origen, cuenta, entregas.recibir_cuentas([cuenta], PAGAR, 36000, EFECTIVO, self.gestion, creditos=[credito.pk]), credito

    def test_credito_de_una_entrega_reabierta_no_se_cobra_por_otro_lado(self):
        _, cuenta, recepcion, credito = self.entrega_con_credito_anterior()
        self.reabrir(recepcion)
        otra, _ = self.despachar(self.juan, [(self.paquete, 10)])
        self.assertEqual(list(entregas.creditos_para_cobrar_en_entrega(self.juan, [otra])), [])
        for intento in (
            lambda: entregas.cobrar_credito(credito, "EFECTIVO", self.gestion),
            lambda: entregas.recibir_cuentas([otra], PAGAR, 36000, EFECTIVO, self.gestion, creditos=[credito.pk]),
        ):
            with self.assertRaisesMessage(ValidationError, "entrega que está reabierta"):
                intento()
        # Si se recibe sin él, queda libre para cobrarse.
        entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.sa)
        entregas.cobrar_credito(credito, "EFECTIVO", self.gestion)

    def test_con_la_cuenta_de_origen_tambien_reabierta(self):
        origen, cuenta, recepcion, credito = self.entrega_con_credito_anterior()
        self.reabrir(recepcion)
        self.reabrir(origen)
        self.client.force_login(self.sa)
        consulta = {"fecha": self.ayer.isoformat(), "cuenta": cuenta.pk}
        self.assertEqual(self.client.get(reverse("entregas"), consulta).context["cobrar"], [credito.pk])
        # Si el crédito se quitó de su cuenta, la otra entrega avisa que le falta.
        entregas.quitar_credito(credito, self.sa)
        self.assertContains(self.client.get(reverse("entregas"), consulta), "traía créditos que ya no se pueden marcar: 1 que ya no existe")

    def test_un_credito_nuevo_no_queda_pagado_antes_de_venderse(self):
        cuenta, _ = self.despachar(self.juan, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.gestion)
        self.envejecer(recepcion)
        posterior = self.caso_b()
        entregas.recibir_cuentas([posterior], PAGAR, 44640, EFECTIVO, self.gestion)
        credito = Credito.objects.get()
        self.reabrir(recepcion)
        entregas.recibir_cuentas([cuenta], PAGAR, 36000, EFECTIVO, self.sa, creditos=[credito.pk])
        credito = Credito.objects.select_related("cuenta__recepcion").get()
        self.assertTrue(credito.pagado)
        self.assertFalse(credito.cobrado_antes_de_entregar)

    def test_anular_una_venta_con_una_entrega_reabierta(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], ACUMULAR, 20000, EFECTIVO, self.gestion)
        venta = registrar_venta(self.hoy, self.carlos, None, "EFECTIVO", [(self.paquete, Decimal("2"))], self.gestion)
        self.reabrir(recepcion)
        entregas.pagar_comision(self.carlos, 800, self.gestion)
        with self.assertRaisesMessage(ValidationError, "tiene una entrega reabierta"):
            anular_venta(venta, "Repetida", self.gestion)
        entregas.recibir_cuentas([cuenta], ACUMULAR, 20000, EFECTIVO, self.sa)
        anular_venta(venta, "Repetida", self.gestion)
        self.assertEqual(entregas.saldo_comision(self.carlos), 3200)

    def test_lo_pagado_de_mas_no_tapa_lo_que_se_debe_a_otros(self):
        de_carlos, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        de_juan, _ = self.despachar(self.juan, [(self.paquete, 10)], self.ayer)
        recepcion = entregas.recibir_cuentas([de_carlos], ACUMULAR, 20000, EFECTIVO, self.gestion)
        entregas.recibir_cuentas([de_juan], ACUMULAR, 20000, EFECTIVO, self.gestion)
        entregas.pagar_comision(self.carlos, 4000, self.gestion)
        self.reabrir(recepcion)
        k = kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)
        self.assertEqual((k["ganancia_por_pagar"], k["ganancia_de_mas"]), (4000, 4000))
        reporte = reportes.comisiones(self.hoy, self.hoy, self.hoy)
        self.assertEqual(sorted(f[-2:] for f in reporte.filas), [[0, 4000], [4000, 0]])

    def test_pasar_a_produccion_con_saldo_negativo_avisa(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        entregas.recibir_cuentas([cuenta], ACUMULAR, 20000, EFECTIVO, self.gestion)
        entregas.pagar_comision(self.carlos, 4000, self.gestion)
        self.reabrir(self.fresca(cuenta).recepcion)
        entregas.guardar_devoluciones(cuenta, {cuenta.despacho.items.get().pk: Decimal("5")}, self.sa)
        entregas.recibir_cuentas([cuenta], ACUMULAR, 10000, EFECTIVO, self.sa)
        self.client.force_login(self.admin)
        datos = {"tipo": "PRODUCCION", "primer_nombre": "Carlos", "primer_apellido": "Prueba", "celular": "300"}
        respuesta = self.client.post(reverse("empleado_editar", args=[self.carlos.pk]), datos, follow=True)
        self.assertContains(respuesta, "$2.000 de más como repartidor")

    def test_las_alertas_de_otros_conservan_su_boton(self):
        cuenta = self.caso_b(self.hoy)
        self.reabrir(entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion))
        for dias in (1, 2):
            self.despachar(self.carlos, [(self.paquete, 1)], self.hoy - timedelta(days=dias))
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(pagina, "Solo el Super admin puede corregirla")
        self.assertContains(pagina, "Recibir los 2 días juntos")

    def test_el_cierre_recuerda_lo_escrito_solo_si_esta_reabierta(self):
        cuenta = self.caso_b(self.ayer)
        consulta = {"fecha": self.ayer.isoformat(), "cuenta": cuenta.pk}
        self.client.force_login(self.sa)
        self.assertEqual(self.client.get(reverse("entregas"), consulta).context["cierre_js"]["recordar"], "")
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        claves = set()
        for _ in range(2):  # cada reapertura empieza de cero
            self.reabrir(recepcion)
            claves.add(self.client.get(reverse("entregas"), consulta).context["cierre_js"]["recordar"])
            entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.sa)
        self.assertEqual(len(claves), 2)

    def test_credito_cobrado_en_otra_entrega_no_se_deshace(self):
        vieja = self.caso_b(self.hoy - timedelta(days=4))
        primera = entregas.recibir_cuentas([vieja], PAGAR, 44640, EFECTIVO, self.gestion)
        credito = Credito.objects.get()
        cuenta, _ = self.despachar(self.juan, [(self.paquete, 10)], self.ayer)
        entregas.recibir_cuentas([cuenta], PAGAR, 36000, EFECTIVO, self.gestion, creditos=[credito.pk])
        self.reabrir(primera)
        credito.refresh_from_db()
        self.assertTrue(credito.pagado)
        with self.assertRaisesMessage(ValidationError, "se cobró en otra entrega"):
            entregas.deshacer_cobro(credito, self.sa)

    def test_despacho_reabierto_cambia_productos_pero_no_repartidor(self):
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)], self.ayer)
        self.reabrir(entregas.recibir_cuentas([cuenta], PAGAR, 16000, EFECTIVO, self.gestion))
        filas = [(item.pk, self.paquete, Decimal("8"))]
        with self.assertRaisesMessage(ValidationError, "no el repartidor ni la fecha"):
            servicios.editar_despacho(cuenta.despacho, self.juan, self.ayer, filas, "", self.sa)
        servicios.editar_despacho(cuenta.despacho, self.carlos, self.ayer, filas, "", self.sa)
        self.assertEqual(entregas.totales(self.fresca(cuenta)).vendido, 16000)

    def test_comentario_obligatorio_y_no_se_reabre_dos_veces(self):
        cuenta = self.caso_b(self.ayer)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        for comentario, mensaje in (("", "Escribe por qué"), ("   ", "Escribe por qué"), ("x" * 301, "máximo 300")):
            with self.subTest(comentario=comentario[:5]), self.assertRaisesMessage(ValidationError, mensaje):
                self.reabrir(recepcion, comentario)
        self.reabrir(recepcion)
        with self.assertRaisesMessage(ValidationError, "ya estaba reabierta"):
            self.reabrir(recepcion)
        antes = Reapertura.objects.get().antes
        self.assertEqual((antes["monto"], antes["cuentas"][0]["comision"]), (44640, 16160))


class PermisosAlReabrirTests(BaseReabrir):
    def setUp(self):
        self.cuenta = self.caso_b(self.ayer)
        self.recepcion = entregas.recibir_cuentas([self.cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        self.url = reverse("entrega_reabrir", args=[self.cuenta.pk])
        self.pagina = {"fecha": self.ayer.isoformat(), "cuenta": self.cuenta.pk}

    def test_solo_el_super_admin_reabre(self):
        for usuario in (self.gestion, self.admin, crear_usuario(R.INFO)):
            with self.subTest(rol=usuario.rol):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(self.url).status_code, 403)
                self.assertEqual(self.client.post(self.url, {"comentario": "x"}).status_code, 403)
                if usuario.rol != R.INFO:
                    self.assertNotContains(self.client.get(reverse("entregas"), self.pagina), "Reabrir entrega")
                with self.assertRaises(ValidationError):
                    entregas.reabrir_entrega(self.recepcion, "x", usuario)
        self.assertFalse(Reapertura.objects.exists())

    def test_popup_y_cierre_prellenado(self):
        self.client.force_login(self.sa)
        self.assertContains(self.client.get(reverse("entregas"), self.pagina), "Reabrir entrega")
        self.assertContains(self.client.get(self.url, **HTMX), "¿Por qué se reabre?")
        self.assertContains(self.client.post(self.url, {"comentario": ""}, **HTMX), "Escribe por qué se reabre")
        respuesta = self.client.post(self.url, {"comentario": "Monto mal escrito"}, **HTMX)
        self.assertIn(f"cuenta={self.cuenta.pk}", respuesta["HX-Redirect"])
        pagina = self.client.get(respuesta["HX-Redirect"])
        self.assertEqual(pagina.context["pestana"], "dia")
        for texto in ("Monto mal escrito", "Reabierta", "se habían recibido $44.640", "La vez anterior recibiste <b>$44.640</b>"):
            self.assertContains(pagina, texto)
        # Se recibe de nuevo desde la vista y el comentario sigue a la vista.
        self.client.post(reverse("entrega_recibir"), {"cuentas": self.cuenta.pk, "modo": PAGAR, "medio": EFECTIVO})
        pagina = self.client.get(reverse("entregas"), self.pagina)
        self.assertEqual(pagina.context["pestana"], "recibidas")
        self.assertContains(pagina, "Monto mal escrito")

    def test_nadie_mas_cambia_una_entrega_reabierta(self):
        entregas.reabrir_entrega(self.recepcion, "Error", self.sa)
        credito, item = Credito.objects.get(), self.cuenta.despacho.items.first()
        for usuario in (self.gestion, self.admin):
            intentos = {
                "devoluciones": lambda: entregas.guardar_devoluciones(self.cuenta, {item.pk: Decimal("1")}, usuario),
                "agregar": lambda: entregas.agregar_credito(self.cuenta, self.cliente, 1000, self.ayer, "", usuario),
                "editar": lambda: entregas.editar_credito(credito, self.cliente, 1000, self.ayer, "", usuario),
                "quitar": lambda: entregas.quitar_credito(credito, usuario),
                "cobrar": lambda: entregas.cobrar_credito(credito, "EFECTIVO", usuario),
                "recibir": lambda: entregas.recibir_cuentas([self.cuenta], PAGAR, 44640, EFECTIVO, usuario),
                "despacho": lambda: servicios.editar_despacho(
                    self.cuenta.despacho, self.juan, self.ayer, [(item.pk, item.producto, Decimal("41"))], "", usuario),
                "pedido": lambda: servicios.agregar_item(
                    self.juan, self.ayer, self.masa, Decimal("1"), usuario, origen="CALENDARIO"),
            }
            for nombre, intento in intentos.items():
                with self.subTest(rol=usuario.rol, intento=nombre), self.assertRaisesMessage(ValidationError, "solo el Super admin"):
                    intento()
            self.client.force_login(usuario)
            pagina = self.client.get(reverse("entregas"), self.pagina)
            self.assertContains(pagina, "Solo el Super admin puede corregirla")
            for oculto in ("Recibir el dinero", "Agregar crédito", "Guardar cambios"):
                self.assertNotContains(pagina, oculto)
            reparto = self.client.get(reverse("en_reparto"), {"fecha": self.ayer.isoformat()})
            self.assertContains(reparto, "Entrega reabierta")
            self.assertNotContains(reparto, "Editar despacho")


class DosPersonasAlTiempoTests(TransactionTestCase):
    def test_solo_una_reapertura(self):
        sa = crear_usuario(R.SUPER_ADMIN)
        empleado, producto = crear_empleado(sa), crear_producto(sa)
        item = servicios.agregar_item(empleado, timezone.localdate(), producto, Decimal("10"), sa)
        servicios.despachar(item.despacho, sa)
        recepcion = entregas.recibir_cuentas([CuentaDia.objects.get()], PAGAR, 16000, EFECTIVO, sa)
        salida = Barrier(2)

        def intentar(n):
            try:
                salida.wait(timeout=10)
                entregas.reabrir_entrega(recepcion, f"Intento {n}", sa)
                return "reabierta"
            except ValidationError:
                return "rechazada"
            finally:
                connection.close()

        with ThreadPoolExecutor(2) as hilos:
            self.assertCountEqual(hilos.map(intentar, range(2)), ["reabierta", "rechazada"])
        self.assertEqual(Reapertura.objects.count(), 1)
