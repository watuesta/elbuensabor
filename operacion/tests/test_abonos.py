"""Entregas parciales: dinero adelantado de cuentas que siguen abiertas (datos inventados)."""

import re
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, unquote, urlsplit

from django.core.exceptions import ValidationError
from django.urls import reverse

from core.tests.utils import crear_usuario

from tablero import kpis, reportes

from .. import entregas, servicios
from ..models import Abono, CuentaDia, Recepcion
from .test_entregas import EFECTIVO, PAGAR
from .test_reabrir import HTMX, BaseReabrir, R

TRANSFERENCIA = Recepcion.Medio.TRANSFERENCIA
MIXTO = Recepcion.Medio.MIXTO


class BaseAbonos(BaseReabrir):
    def dia(self, paquetes=10, fecha=None, empleado=None):
        """Con 20 % y $2.000 el paquete: 10 paquetes = $20.000 vendidos y $16.000 por entregar."""
        cuenta, items = self.despachar(empleado or self.carlos, [(self.paquete, paquetes)], fecha)
        return cuenta, items[0]

    def abonar(self, valor, medio=EFECTIVO, usuario=None, **extra):
        return entregas.registrar_abono(self.carlos, valor, medio, usuario or self.gestion, **extra)

    def falta(self):
        return entregas.dias_por_abonar(self.carlos)[1]

    def recibir(self, *cuentas, usuario=None, **extra):
        return entregas.recibir_cuentas(list(cuentas), PAGAR, None, EFECTIVO, usuario or self.gestion, **extra)


class ReglasDeAbonosTests(BaseAbonos):
    def test_parcial_y_cierre_con_lo_que_falta(self):
        cuenta, _ = self.dia(63)  # $126.000 → ganancia 25.200 → debe 100.800
        self.abonar(50000)
        cuenta = self.fresca(cuenta)
        self.assertEqual((cuenta.estado, cuenta.abonado, self.falta()), (CuentaDia.Estado.EN_PROCESO, 50000, 50800))
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)  # la ganancia se causa al cerrar
        recepcion = self.recibir(cuenta, visto=50800)
        self.assertEqual((recepcion.monto_recibido, recepcion.dinero_esperado, recepcion.diferencia), (50800, 50800, 0))
        cuenta = self.fresca(cuenta)
        self.assertEqual((cuenta.dinero_esperado, cuenta.comision), (100800, 25200))
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)

    def test_reparte_del_dia_mas_viejo_al_mas_nuevo(self):
        nueva, _ = self.dia()
        vieja, _ = self.dia(fecha=self.ayer)
        abono = self.abonar(20000)
        self.assertEqual({p.cuenta_id: p.valor for p in abono.partes.all()}, {vieja.pk: 16000, nueva.pk: 4000})
        self.assertEqual(self.falta(), 12000)
        # El día cubierto no se cierra solo: se revisa y se recibe en $0.
        self.assertEqual(self.fresca(vieja).estado, CuentaDia.Estado.EN_PROCESO)
        self.assertEqual(self.recibir(vieja).monto_recibido, 0)
        self.assertEqual(self.recibir(nueva).monto_recibido, 12000)

    def test_dias_juntos_descuentan_lo_abonado(self):
        vieja, _ = self.dia(fecha=self.ayer)
        nueva, _ = self.dia()
        self.abonar(20000)
        self.assertEqual(self.recibir(vieja, nueva, visto=12000).monto_recibido, 12000)

    def test_solo_menor_que_lo_que_falta(self):
        self.dia()
        for valor in (0, 16000, 20000):
            with self.subTest(valor=valor), self.assertRaises(ValidationError):
                self.abonar(valor)
        self.assertFalse(Abono.objects.exists())

    def test_sin_cuentas_pendientes(self):
        with self.assertRaisesMessage(ValidationError, "no tiene cuentas pendientes"):
            self.abonar(1000)

    def test_si_la_cuenta_cambio_no_se_registra(self):
        self.dia()
        with self.assertRaisesMessage(ValidationError, "ahora faltan $16.000"):
            self.abonar(5000, visto=20000)

    def test_mixto_debe_sumar_el_valor(self):
        self.dia()
        with self.assertRaises(ValidationError):
            self.abonar(10000, MIXTO, efectivo=4000, transferencia=5000)
        abono = self.abonar(10000, MIXTO, efectivo=4000, transferencia=6000)
        self.assertEqual((abono.monto_efectivo, abono.monto_transferencia), (4000, 6000))

    def test_varias_parciales_se_suman(self):
        cuenta, _ = self.dia()
        self.abonar(5000)
        self.abonar(6000, TRANSFERENCIA)
        self.assertEqual((self.fresca(cuenta).abonado, self.falta()), (11000, 5000))

    def test_entregado_de_mas_no_deja_cerrar(self):
        cuenta, item = self.dia()
        abono = self.abonar(15000)
        entregas.guardar_devoluciones(cuenta, {item.pk: Decimal("5")}, self.gestion)  # ahora debe 8.000
        self.assertEqual(self.falta(), 0)
        with self.assertRaisesMessage(ValidationError, "$7.000 más de lo que ahora debe"):
            self.recibir(cuenta)
        entregas.anular_abono(abono, "Era otro valor", self.gestion)
        self.assertEqual(self.recibir(cuenta).monto_recibido, 8000)

    def test_lo_de_mas_de_un_dia_cubre_otro_al_recibir_juntos(self):
        vieja, item = self.dia(fecha=self.ayer)
        nueva, _ = self.dia()
        self.abonar(15000)  # todo al día viejo
        entregas.guardar_devoluciones(vieja, {item.pk: Decimal("5")}, self.gestion)  # ese día debe 8.000
        self.assertEqual(self.falta(), 9000)
        self.assertEqual(self.recibir(vieja, nueva).monto_recibido, 9000)

    def test_con_creditos_anteriores(self):
        antes, _ = self.dia(fecha=self.ayer)
        credito = entregas.agregar_credito(antes, self.cliente, 4000, self.ayer, "", self.gestion)
        self.recibir(antes)
        cuenta, _ = self.dia()
        self.abonar(10000)
        recepcion = self.recibir(cuenta, creditos=[credito.pk])
        self.assertEqual((recepcion.monto_recibido, recepcion.total_creditos_cobrados), (10000, 4000))

    def test_anular_libera_y_deja_el_registro(self):
        cuenta, _ = self.dia()
        abono = self.abonar(5000)
        with self.assertRaisesMessage(ValidationError, "Escribe por qué"):
            entregas.anular_abono(abono, "  ", self.gestion)
        entregas.anular_abono(abono, "Valor mal escrito", self.admin)
        abono.refresh_from_db()
        self.assertEqual((abono.anulado, abono.anulado_por, abono.motivo_anulacion), (True, self.admin, "Valor mal escrito"))
        self.assertEqual((self.fresca(cuenta).abonado, self.falta()), (0, 16000))
        with self.assertRaisesMessage(ValidationError, "ya estaba anulada"):
            entregas.anular_abono(abono, "Otra vez", self.gestion)

    def test_no_se_anula_con_la_cuenta_recibida(self):
        cuenta, _ = self.dia()
        abono = self.abonar(5000)
        self.recibir(cuenta)
        with self.assertRaisesMessage(ValidationError, "ya se recibió"):
            entregas.anular_abono(abono, "Error", self.sa)

    def test_con_parcial_no_cambia_de_repartidor_ni_de_fecha(self):
        cuenta, item = self.dia()
        abono = self.abonar(5000)
        filas = [(item.pk, self.paquete, item.cantidad)]
        with self.assertRaisesMessage(ValidationError, "entregas parciales"):
            servicios.editar_despacho(cuenta.despacho, self.juan, self.hoy, filas, "", self.gestion)
        entregas.anular_abono(abono, "Error", self.gestion)
        servicios.editar_despacho(cuenta.despacho, self.juan, self.hoy, filas, "", self.gestion)


class ReabrirConAbonosTests(BaseAbonos):
    def test_reabrir_conserva_la_parcial_y_solo_recibe_lo_que_falta(self):
        cuenta, _ = self.dia()
        abono = self.abonar(5000)
        recepcion = self.recibir(cuenta)
        entregas.reabrir_entrega(recepcion, "Revisar", self.sa)
        self.assertEqual(self.fresca(cuenta).abonado, 5000)
        self.assertEqual(entregas.dias_por_abonar(self.carlos), ([], 0))  # reabierta: sin parciales nuevas
        with self.assertRaisesMessage(ValidationError, "solo el Super admin"):
            entregas.anular_abono(abono, "Error", self.gestion)
        self.assertEqual(self.recibir(cuenta, usuario=self.sa).monto_recibido, 11000)


class ResumenConAbonosTests(BaseAbonos):
    def cifras(self, dia):
        k = kpis.kpis_periodo(dia, dia, self.hoy)
        return k["recibido"], k["por_recibir"]

    def test_cuenta_el_dia_que_se_entrega_y_no_se_duplica(self):
        cuenta, _ = self.dia(fecha=self.ayer)
        abono = self.abonar(5000, TRANSFERENCIA)
        Abono.objects.filter(pk=abono.pk).update(creado_en=abono.creado_en - timedelta(days=1))
        self.assertEqual(self.cifras(self.ayer), (5000, 15000))  # por recibir: 20.000 entregados − 5.000
        self.recibir(cuenta)
        self.assertEqual(self.cifras(self.hoy), (11000, 0))
        k = kpis.kpis_periodo(self.ayer, self.hoy, self.hoy)
        self.assertEqual((k["recibido"], k["entregas_parciales"], k["medio_recibido"]), (16000, 1, "varios medios"))

    def test_una_anulada_no_cuenta(self):
        self.dia()
        entregas.anular_abono(self.abonar(5000), "Error", self.gestion)
        self.assertEqual(self.cifras(self.hoy), (0, 20000))

    def test_por_vendedor_y_para_atender_restan_lo_entregado(self):
        self.dia(fecha=self.ayer)
        self.dia()
        self.abonar(5000)
        fila = next(f for f in kpis.por_vendedor([]) if f["empleado"] == self.carlos)
        self.assertEqual(fila["por_recibir"], 35000)
        urls = {"juntos": lambda e: "", "credito": lambda c: "", "factura": lambda f: "", "calendario": ""}
        alerta = next(a for a in kpis.para_atender(self.hoy, urls) if "sin entregar cuentas" in a.titulo)
        self.assertIn("$35.000", alerta.detalle)


class VistasDeAbonosTests(BaseAbonos):
    def url(self):
        return reverse("abono_registrar", args=[self.carlos.pk])

    def entrar(self, usuario=None):
        self.client.force_login(usuario or self.gestion)

    def test_registrar_desde_el_popup_guarda_tambien_las_devoluciones(self):
        cuenta, item = self.dia()
        self.entrar()
        campos = {f"devuelto_{item.pk}": "5", "cuenta": cuenta.pk}
        popup = self.client.get(self.url(), campos, **HTMX)
        self.assertContains(popup, "Entrega parcial")
        self.assertEqual(popup.context["falta"], 8000)  # ya con la devolución escrita…
        item.refresh_from_db()
        self.assertEqual(item.devuelto, 0)  # …pero todavía sin guardarla
        datos = {**campos, "valor": "3.000", "medio": EFECTIVO, "visto": "8000"}
        respuesta = self.client.post(self.url(), datos, **HTMX)
        self.assertIn("HX-Redirect", respuesta)
        item.refresh_from_db()
        self.assertEqual((item.devuelto, Abono.objects.get().valor), (Decimal("5"), 3000))

    def test_un_valor_que_no_sirve_no_guarda_nada(self):
        cuenta, item = self.dia()
        self.entrar()
        datos = {f"devuelto_{item.pk}": "5", "cuenta": cuenta.pk, "valor": "9.000", "medio": EFECTIVO}
        self.assertContains(self.client.post(self.url(), datos, **HTMX), "debe ser menor")
        item.refresh_from_db()
        self.assertEqual((item.devuelto, Abono.objects.count()), (0, 0))

    def test_la_cuenta_muestra_lo_entregado_y_lo_que_falta(self):
        cuenta, _ = self.dia()
        abono = self.abonar(5000)
        self.entrar()
        pagina = self.client.get(reverse("entregas"))
        for texto in ("Falta por entregar", "Entregas parciales", "Parcial · falta $11.000", "Registrar entrega parcial",
                      reverse("abono_anular", args=[abono.pk])):
            self.assertContains(pagina, texto)
        self.assertEqual(pagina.context["cierre_js"]["abonado"], 5000)
        estado = self.client.get(reverse("entregas_estado", args=[self.carlos.pk]), **HTMX)
        self.assertContains(estado, "entregó $5.000")
        self.recibir(cuenta)
        recibida = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(recibida, "Recibido al cerrar")
        self.assertNotContains(recibida, reverse("abono_anular", args=[abono.pk]))

    def test_dias_juntos_muestra_la_parcial(self):
        self.dia(fecha=self.ayer)
        self.dia()
        self.abonar(20000)
        self.entrar()
        pagina = self.client.get(reverse("entregas"), {"juntos": self.carlos.pk, "pestana": "todo"})
        self.assertContains(pagina, "Cubre ")
        self.assertContains(pagina, "Falta por entregar")
        self.assertEqual(pagina.context["total_pendiente"], 20000)

    def test_sin_parciales_la_pantalla_dice_debe_entregar(self):
        self.dia()
        self.entrar()
        pagina = self.client.get(reverse("entregas"))
        self.assertContains(pagina, "Debe entregar")
        self.assertNotContains(pagina, "Falta por entregar")

    def test_anular_desde_el_popup(self):
        self.dia()
        abono = self.abonar(5000)
        self.entrar()
        url = reverse("abono_anular", args=[abono.pk])
        self.assertContains(self.client.get(url, **HTMX), "Anular entrega parcial")
        self.assertContains(self.client.post(url, {"motivo": ""}, **HTMX), "Escribe por qué")
        self.client.post(url, {"motivo": "Valor mal escrito"}, **HTMX)
        self.assertContains(self.client.get(reverse("entregas")), "Valor mal escrito")

    def test_info_no_registra_ni_anula(self):
        self.dia()
        abono = self.abonar(5000)
        self.entrar(crear_usuario(R.INFO))
        self.assertEqual(self.client.get(self.url()).status_code, 403)
        self.assertEqual(self.client.get(reverse("abono_anular", args=[abono.pk])).status_code, 403)

    def test_reporte_de_parciales_y_columna_en_cuentas(self):
        cuenta, _ = self.dia()
        self.abonar(5000)
        fila = reportes.entregas_parciales(self.hoy, self.hoy, self.hoy).filas[0]
        self.assertEqual((fila[0], fila[3]), (self.hoy, 5000))
        self.recibir(cuenta)
        reporte = reportes.cuentas_recibidas(self.hoy, self.hoy, self.hoy)
        columnas = [c.titulo for c in reporte.columnas]
        fila = reporte.filas[0]
        self.assertEqual((fila[columnas.index("Parciales antes del cierre")], fila[columnas.index("Recibido al cerrar")]), (5000, 11000))

    def test_los_popups_vuelven_a_la_misma_cuenta_y_pestana(self):
        self.dia(fecha=self.ayer)
        cuenta, _ = self.dia()
        self.abonar(20000)
        self.entrar()
        pagina = self.client.get(reverse("entregas"), {"pestana": "todo", "cuenta": cuenta.pk}).content.decode()
        volveres = re.findall(r"volver=([^\"&]+)", pagina)
        self.assertTrue(volveres)
        for volver in volveres:
            self.assertEqual(parse_qs(urlsplit(unquote(volver)).query)["cuenta"], [str(cuenta.pk)])

    def test_un_dia_cubierto_sigue_ofreciendo_la_parcial_si_debe_otros(self):
        vieja, _ = self.dia(fecha=self.ayer)
        self.dia()
        self.abonar(16000)
        self.entrar()
        pagina = self.client.get(reverse("entregas"), {"pestana": "todo", "cuenta": vieja.pk})
        self.assertContains(pagina, "Registrar entrega parcial")
        self.assertNotContains(pagina, 'cierre__parcial" x-show')  # no depende del valor de la cuenta en pantalla

    def test_una_parcial_anulada_no_sale_en_la_cuenta_de_otro(self):
        cuenta, item = self.dia()
        entregas.anular_abono(self.abonar(5000), "Error", self.gestion)
        servicios.editar_despacho(cuenta.despacho, self.juan, self.hoy, [(item.pk, self.paquete, item.cantidad)], "", self.gestion)
        self.entrar()
        self.assertEqual(self.client.get(reverse("entregas"), {"cuenta": cuenta.pk}).context["abonos"], [])

    def test_de_mas_solo_propone_salidas_posibles(self):
        vieja, _ = self.dia(fecha=self.ayer)
        nueva, item = self.dia()
        abono = self.abonar(20000)  # 16.000 al día viejo y 4.000 al nuevo
        self.recibir(vieja)
        entregas.guardar_devoluciones(nueva, {item.pk: Decimal("9")}, self.gestion)  # ahora debe 1.600
        with self.assertRaises(ValidationError) as error:
            self.recibir(nueva)
        texto = " ".join(error.exception.messages)
        self.assertIn("reabrir", texto)
        self.assertNotIn("junto con otros", texto)
        self.entrar()
        self.assertContains(self.client.get(reverse("entregas"), {"cuenta": nueva.pk}), "reabrir la entrega")
        self.assertFalse(abono.anulado)

    def test_un_cierre_en_cero_no_cambia_el_medio_recibido(self):
        vieja, _ = self.dia(fecha=self.ayer)
        self.dia()
        self.abonar(20000, TRANSFERENCIA)
        self.recibir(vieja)  # $0, con «Efectivo» marcado
        self.assertEqual(kpis.kpis_periodo(self.hoy, self.hoy, self.hoy)["medio_recibido"], "transferencia")
