from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import dateformat, timezone
from django.utils.formats import date_format

from catalogo.models import Producto
from core.tests.utils import crear_usuario
from operacion import calculos, entregas, servicios
from operacion.models import ComisionMovimiento, CuentaDia, Credito, Recepcion
from personas.models import Cliente, Empleado
from usuarios.models import Usuario

from .utils import crear_empleado, crear_producto

R = Usuario.Rol
PAGAR = CuentaDia.ModoComision.PAGAR_HOY
ACUMULAR = CuentaDia.ModoComision.ACUMULAR
EFECTIVO = Recepcion.Medio.EFECTIVO


class FormulasTests(SimpleTestCase):
    def test_formulas_de_las_reglas(self):
        self.assertEqual(calculos.vendido(90800, 10000), 80800)
        self.assertEqual(calculos.dinero_a_recibir(80800, 20000, 16160), 44640)
        self.assertEqual(calculos.diferencia(44640, 44640), 0)
        self.assertEqual(calculos.diferencia(40000, 44640), -4640)


class BaseEntregas(TestCase):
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

    def despachar(self, empleado, lineas, fecha=None):
        """lineas: [(producto, cantidad)] -> (cuenta, [items])"""
        items = [
            servicios.agregar_item(empleado, fecha or self.hoy, producto, Decimal(cantidad), self.gestion)
            for producto, cantidad in lineas
        ]
        servicios.despachar(items[0].despacho, self.gestion)
        return CuentaDia.objects.get(despacho=items[0].despacho), items

    def caso_b(self, fecha=None):
        """Juan Carlos, jueves 17 dic: 40 paquetes (devolvió 5) + 6 kg, crédito de $20.000."""
        cuenta, (paquetes, _) = self.despachar(self.juan, [(self.paquete, 40), (self.masa, 6)], fecha)
        entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("5")}, self.gestion)
        entregas.agregar_credito(cuenta, self.cliente, 20000, cuenta.fecha, "10 PAQUETE AREPA 300 X12 UND", self.gestion)
        return cuenta


class CasosDeLasReglasTests(BaseEntregas):
    def carlos_caso_a(self):
        # $127.000 vendido: 50 paquetes + 10 kg + 5 kg (del calendario en el mockup).
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 50), (self.masa, 10), (self.masa, 5)])
        entregas.agregar_credito(cuenta, self.cliente, 9000, self.hoy, "", self.gestion)
        return cuenta

    def test_caso_a_pagar_hoy(self):
        cuenta = self.carlos_caso_a()
        t = entregas.totales(cuenta)
        self.assertEqual((t.vendido, t.creditos, t.comision), (127000, 9000, 25400))
        self.assertEqual(t.dinero_a_recibir(PAGAR), 92600)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 92600, EFECTIVO, self.gestion)
        self.assertEqual(recepcion.diferencia, 0)
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)

    def test_caso_a_acumular(self):
        cuenta = self.carlos_caso_a()
        self.assertEqual(entregas.totales(cuenta).dinero_a_recibir(ACUMULAR), 118000)
        entregas.recibir_cuentas([cuenta], ACUMULAR, 118000, EFECTIVO, self.gestion)
        self.assertEqual(entregas.saldo_comision(self.carlos), 25400)

    def test_caso_b_cuenta_del_17_dic(self):
        cuenta = self.caso_b()
        t = entregas.totales(cuenta)
        self.assertEqual((t.entregado, t.devuelto, t.vendido), (90800, 10000, 80800))
        self.assertEqual((t.creditos, t.comision), (20000, 16160))
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        self.assertEqual((recepcion.dinero_esperado, recepcion.diferencia), (44640, 0))
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.estado, CuentaDia.Estado.RECIBIDA)
        self.assertEqual(cuenta.total_vendido, 80800)
        self.assertEqual(cuenta.dinero_esperado, 44640)
        self.assertEqual(cuenta.porcentaje_aplicado, Decimal("20"))

    def test_no_muestra_comentarios_de_la_plantilla(self):
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"))
        self.assertNotContains(pagina, "{#")
        self.assertNotContains(pagina, "Cada acción recarga")

    def test_devoluciones_muestra_quien_asigno_cada_producto(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(pagina, f'<span class="pastilla pastilla--borde">{self.gestion}</span>', html=True)
        self.assertNotContains(pagina, '<span class="pastilla">calendario</span>', html=True)
        cuenta.despacho.items.update(origen="CALENDARIO")
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(pagina, '<span class="pastilla">calendario</span>', html=True)

    def test_cuenta_muestra_el_apodo(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        self.client.force_login(self.gestion)
        self.assertNotContains(self.client.get(reverse("entregas"), {"cuenta": cuenta.pk}), 'pastilla--apodo" title="Apodo">')  # la del buscador es compacta
        self.carlos.apodo = "Memín"
        self.carlos.save()
        respuesta = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(respuesta, '<span class="pastilla pastilla--apodo" title="Apodo">Memín</span>', html=True)

    def test_caso_c_total_pendiente(self):
        jueves, viernes = self.hoy - timedelta(days=2), self.hoy - timedelta(days=1)
        self.despachar(self.juan, [(self.paquete, 40), (self.masa, 6)], jueves)  # $90.800
        self.despachar(self.juan, [(self.paquete, 35)], viernes)  # $70.000
        self.despachar(self.juan, [(self.paquete, 30), (self.masa, 8)])  # $74.400
        self.despachar(self.carlos, [(self.paquete, 50), (self.masa, 10), (self.masa, 5)])  # $127.000
        self.client.force_login(self.gestion)
        respuesta = self.client.get(reverse("entregas"), {"pestana": "todo"})
        grupos = {g["empleado"].pk: g["total"] for g in respuesta.context["grupos"]}
        self.assertEqual(grupos[self.juan.pk], 235200)
        self.assertEqual(respuesta.context["total_pendiente"], 362200)
        self.assertEqual(respuesta.context["n_todo"], 4)
        # Alerta de Juan Carlos con «Recibir los 3 días juntos».
        self.assertEqual([a["empleado"] for a in respuesta.context["alertas"]], [self.juan])
        self.assertContains(respuesta, "Recibir los 3 días juntos")


class PestanasDeCuentasTests(BaseEntregas):
    """Por recibir del día (la de entrada), recibidas del día y pendientes de todos los días."""

    def setUp(self):
        self.client.force_login(self.gestion)
        self.ayer = self.hoy - timedelta(days=1)
        self.vieja, _ = self.despachar(self.juan, [(self.paquete, 1)], self.ayer)
        self.de_juan, _ = self.despachar(self.juan, [(self.paquete, 10)])
        self.de_carlos, _ = self.despachar(self.carlos, [(self.paquete, 5)])

    def ver(self, **consulta):
        respuesta = self.client.get(reverse("entregas"), consulta)
        return respuesta, [c.pk for g in respuesta.context["grupos"] for c in g["cuentas"]]

    def recibir_carlos(self):
        return self.client.post(
            reverse("entrega_recibir"), {"cuentas": [self.de_carlos.pk], "modo": PAGAR, "monto": "8.000", "medio": EFECTIVO}
        )

    def test_lo_recibido_sale_de_por_recibir(self):
        respuesta, cuentas = self.ver()
        self.assertCountEqual(cuentas, [self.de_juan.pk, self.de_carlos.pk])
        self.assertContains(respuesta, "Por recibir hoy (2)")
        self.assertContains(respuesta, "1 cuenta pendiente de otros días")
        volver = self.recibir_carlos()
        self.assertEqual(volver.url, reverse("entregas"))  # sigue en «Por recibir», con la siguiente
        respuesta, cuentas = self.ver()
        self.assertEqual(cuentas, [self.de_juan.pk])
        self.assertContains(respuesta, '<span class="dinero">$20.000</span> pendiente · 1 de 2 recibidas')
        self.assertContains(respuesta, "Recibidas hoy (1)")
        self.assertContains(respuesta, "Pendientes de todos los días (2)")
        self.assertEqual(self.ver(pestana="recibidas")[1], [self.de_carlos.pk])
        self.assertCountEqual(self.ver(pestana="todo")[1], [self.vieja.pk, self.de_juan.pk])

    def test_enlace_a_una_cuenta_abre_su_pestana(self):
        self.recibir_carlos()
        for cuenta, pestana in ((self.de_carlos, "recibidas"), (self.de_juan, "dia")):
            for pedida in ("dia", "recibidas"):
                with self.subTest(cuenta=cuenta.pk, pedida=pedida):
                    respuesta, cuentas = self.ver(cuenta=cuenta.pk, pestana=pedida)
                    self.assertEqual(respuesta.context["pestana"], pestana)
                    self.assertIn(cuenta.pk, cuentas)
                    self.assertContains(respuesta, "ficha-cuenta--elegida", count=1)

    def test_cuenta_sin_fecha_abre_su_dia(self):
        # Página abierta antes de medianoche: ?cuenta= sin fecha ya no es de «hoy».
        respuesta, cuentas = self.ver(cuenta=self.vieja.pk)
        self.assertEqual((respuesta.context["fecha"], cuentas), (self.ayer, [self.vieja.pk]))
        # Los formularios llevan la fecha: al recibir se vuelve al día que se estaba cerrando.
        self.assertIn(f"fecha={self.ayer.isoformat()}", respuesta.context["consulta"])
        self.assertIn(f"fecha={self.hoy.isoformat()}", self.ver()[0].context["consulta"])

    def test_vendedor_filtra_lista_y_cantidades(self):
        respuesta, cuentas = self.ver(vendedor=self.carlos.pk)
        self.assertEqual(cuentas, [self.de_carlos.pk])
        self.assertEqual((respuesta.context["n_dia"], respuesta.context["n_todo"]), (1, 1))

    def test_dia_sin_nada_por_recibir(self):
        self.client.post(
            reverse("entrega_recibir"), {"cuentas": [self.vieja.pk], "modo": PAGAR, "monto": "1.600", "medio": EFECTIVO}
        )
        respuesta, cuentas = self.ver(fecha=self.ayer.isoformat())
        self.assertEqual(cuentas, [])
        self.assertContains(respuesta, "Ya se recibió todo lo del")
        self.assertContains(respuesta, "Por recibir del")
        # Al cambiar de día se conserva «Recibidas»; «todos los días» vuelve a «Por recibir».
        self.assertEqual(self.ver(pestana="recibidas")[0].context["pestana_dia"], "recibidas")
        self.assertEqual(self.ver(pestana="todo")[0].context["pestana_dia"], "dia")

    def test_revisar_un_dia_desde_juntos(self):
        respuesta, _ = self.ver(juntos=self.juan.pk)
        self.assertContains(respuesta, f"?pestana=todo&amp;cuenta={self.vieja.pk}")
        self.assertContains(respuesta, f"?pestana=todo&amp;vendedor={self.juan.pk}")


class ReglasDeEntregasTests(BaseEntregas):
    def test_despachar_crea_la_cuenta_pendiente(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 2)])
        self.assertEqual(cuenta.estado, CuentaDia.Estado.PENDIENTE)
        self.assertIn(cuenta, entregas.pendientes())

    def test_devuelto_no_supera_lo_entregado(self):
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        with self.assertRaisesMessage(ValidationError, "no se pueden devolver más de 10"):
            entregas.guardar_devoluciones(cuenta, {item.pk: Decimal("11")}, self.gestion)
        with self.assertRaises(ValidationError):
            entregas.leer_devuelto("-1")
        self.assertEqual(entregas.leer_devuelto(""), 0)
        self.assertEqual(entregas.leer_devuelto("2,5"), Decimal("2.5"))

    def test_devolucion_marca_en_proceso(self):
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        entregas.guardar_devoluciones(cuenta, {item.pk: Decimal("2")}, self.gestion)
        cuenta.refresh_from_db()
        self.assertEqual(cuenta.estado, CuentaDia.Estado.EN_PROCESO)

    def test_cambiar_porcentaje_no_altera_cuentas_cerradas(self):
        cuenta = self.caso_b()
        entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        Empleado.objects.filter(pk=self.juan.pk).update(porcentaje_ganancia=Decimal("30"))
        cuenta = CuentaDia.objects.select_related("despacho__empleado").get(pk=cuenta.pk)
        t = entregas.totales(cuenta)
        self.assertEqual((t.porcentaje, t.comision), (Decimal("20"), 16160))

    def test_cuenta_abierta_usa_el_porcentaje_actual(self):
        cuenta = self.caso_b()
        Empleado.objects.filter(pk=self.juan.pk).update(porcentaje_ganancia=Decimal("25"))
        cuenta = CuentaDia.objects.select_related("despacho__empleado").get(pk=cuenta.pk)
        self.assertEqual(entregas.totales(cuenta).comision, 20200)

    def test_recibir_varios_dias_juntos(self):
        jueves = self.caso_b(self.hoy - timedelta(days=2))
        viernes, _ = self.despachar(self.juan, [(self.paquete, 35)], self.hoy - timedelta(days=1))
        # 44.640 + (70.000 − 14.000) = 100.640
        recepcion = entregas.recibir_cuentas([viernes, jueves], PAGAR, 100000, EFECTIVO, self.gestion)
        self.assertEqual(recepcion.dinero_esperado, 100640)
        self.assertEqual(recepcion.diferencia, -640)
        self.assertEqual(recepcion.cuentas.count(), 2)
        self.assertFalse(entregas.pendientes().exists())
        self.assertEqual(ComisionMovimiento.objects.filter(tipo="CAUSADA").count(), 2)

    def test_diferencia_distinta_de_cero_queda_registrada(self):
        cuenta = self.caso_b()
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 50000, EFECTIVO, self.gestion)
        self.assertEqual(recepcion.diferencia, 5360)

    def test_no_se_reciben_juntas_cuentas_de_vendedores_distintos(self):
        a, _ = self.despachar(self.carlos, [(self.paquete, 1)])
        b, _ = self.despachar(self.juan, [(self.paquete, 1)])
        with self.assertRaisesMessage(ValidationError, "mismo vendedor"):
            entregas.recibir_cuentas([a, b], PAGAR, 0, EFECTIVO, self.gestion)

    def test_no_se_recibe_dos_veces(self):
        cuenta = self.caso_b()
        entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        with self.assertRaisesMessage(ValidationError, "ya se recibió"):
            entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)

    def test_pago_mixto_debe_sumar_el_monto(self):
        cuenta = self.caso_b()
        with self.assertRaisesMessage(ValidationError, "debe sumar"):
            entregas.recibir_cuentas([cuenta], PAGAR, 44640, Recepcion.Medio.MIXTO, self.gestion, efectivo=40000, transferencia=1000)
        recepcion = entregas.recibir_cuentas(
            [cuenta], PAGAR, 44640, Recepcion.Medio.MIXTO, self.gestion, efectivo=40000, transferencia=4640
        )
        self.assertEqual((recepcion.monto_efectivo, recepcion.monto_transferencia), (40000, 4640))

    def test_creditos_no_superan_lo_vendido(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 3)])
        with self.assertRaisesMessage(ValidationError, "superarían lo despachado"):
            entregas.agregar_credito(cuenta, self.cliente, 7000, self.hoy, "", self.gestion)
        entregas.agregar_credito(cuenta, self.cliente, 5000, self.hoy, "", self.gestion)
        entregas.guardar_devoluciones(cuenta, {cuenta.despacho.items.get().pk: Decimal("2")}, self.gestion)
        with self.assertRaisesMessage(ValidationError, "superan lo vendido"):
            entregas.recibir_cuentas([cuenta], PAGAR, 0, EFECTIVO, self.gestion)

    def test_credito_queda_a_nombre_del_vendedor_y_se_edita_antes_de_cerrar(self):
        cuenta = self.caso_b()
        credito = Credito.objects.get()
        self.assertEqual((credito.vendedor, credito.cliente), (self.juan, self.cliente))
        entregas.editar_credito(credito, self.cliente, 15000, credito.fecha, "", self.gestion)
        entregas.recibir_cuentas([cuenta], PAGAR, 49640, EFECTIVO, self.gestion)
        with self.assertRaisesMessage(ValidationError, "ya se recibió"):
            entregas.quitar_credito(credito, self.gestion)
        with self.assertRaisesMessage(ValidationError, "ya se recibió"):
            entregas.agregar_credito(cuenta, self.cliente, 1000, self.hoy, "", self.gestion)

    def test_credito_futuro_o_en_cero_no(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        with self.assertRaises(ValidationError):
            entregas.agregar_credito(cuenta, self.cliente, 0, self.hoy, "", self.gestion)
        with self.assertRaisesMessage(ValidationError, "futura"):
            entregas.agregar_credito(cuenta, self.cliente, 1000, self.hoy + timedelta(days=1), "", self.gestion)

    def test_cobrar_credito_despues(self):
        cuenta = self.caso_b()
        credito = Credito.objects.get()
        entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        with self.assertRaisesMessage(ValidationError, "efectivo o transferencia"):
            entregas.cobrar_credito(credito, "", self.gestion)
        entregas.cobrar_credito(credito, "EFECTIVO", self.gestion)
        credito.refresh_from_db()
        self.assertTrue(credito.pagado)
        self.assertEqual((credito.pagado_por, credito.medio_pago), (self.gestion, "EFECTIVO"))
        self.assertFalse(credito.cobrado_antes_de_entregar)
        with self.assertRaisesMessage(ValidationError, "ya estaba cobrado"):
            entregas.cobrar_credito(credito, "EFECTIVO", self.gestion)

    def test_credito_cobrado_antes_de_la_entrega(self):
        """El negocio cobró en la tarde: el vendedor no entrega ese valor y su ganancia no cambia."""
        cuenta = self.caso_b()
        credito = Credito.objects.get()
        entregas.cobrar_credito(credito, "TRANSFERENCIA", self.gestion)
        credito.refresh_from_db()
        self.assertTrue(credito.cobrado_antes_de_entregar)
        t = entregas.totales(cuenta)
        self.assertEqual((t.creditos, t.dinero_a_recibir(PAGAR)), (20000, 44640))
        entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        credito.refresh_from_db()
        self.assertTrue(credito.cobrado_antes_de_entregar)

    def test_credito_ya_cobrado_al_registrarlo(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        credito = entregas.agregar_credito(cuenta, self.cliente, 4000, self.hoy, "", self.gestion, "EFECTIVO")
        self.assertTrue(credito.pagado)
        self.assertEqual((credito.medio_pago, credito.pagado_por), ("EFECTIVO", self.gestion))
        with self.assertRaisesMessage(ValidationError, "efectivo o transferencia"):
            entregas.agregar_credito(cuenta, self.cliente, 1000, self.hoy, "", self.gestion, "CHEQUE")

    def test_pagar_ganancia_acumulada(self):
        cuenta = self.caso_b()
        entregas.recibir_cuentas([cuenta], ACUMULAR, 60800, EFECTIVO, self.gestion)
        self.assertEqual(entregas.saldo_comision(self.juan), 16160)
        with self.assertRaisesMessage(ValidationError, "no se puede pagar más"):
            entregas.pagar_comision(self.juan, 20000, self.gestion)
        entregas.pagar_comision(self.juan, 10000, self.gestion)
        self.assertEqual(entregas.saldo_comision(self.juan), 6160)

    def test_despacho_con_cuenta_recibida_no_se_cambia(self):
        cuenta = self.caso_b()
        entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        filas = [(i.pk, i.producto, i.cantidad) for i in cuenta.despacho.items.all()]
        with self.assertRaisesMessage(ValidationError, "ya se recibió"):
            servicios.editar_despacho(cuenta.despacho, self.juan, cuenta.fecha, filas, "", self.gestion)

    def test_pedido_no_se_suma_a_una_cuenta_recibida(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 1)])
        entregas.recibir_cuentas([cuenta], PAGAR, 1600, EFECTIVO, self.gestion)
        with self.assertRaisesMessage(ValidationError, "ya se recibió"):
            servicios.agregar_item(self.carlos, self.hoy, self.masa, Decimal("1"), self.gestion, origen="CALENDARIO")

    def test_editar_despacho_respeta_las_devoluciones(self):
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        entregas.guardar_devoluciones(cuenta, {item.pk: Decimal("4")}, self.gestion)
        with self.assertRaisesMessage(ValidationError, "no puede ser menor"):
            servicios.editar_despacho(cuenta.despacho, self.carlos, self.hoy, [(item.pk, self.paquete, Decimal("3"))], "", self.gestion)
        with self.assertRaisesMessage(ValidationError, "otro empleado"):
            servicios.editar_despacho(cuenta.despacho, self.juan, self.hoy, [(item.pk, self.paquete, Decimal("10"))], "", self.gestion)


class TipoDeEmpleadoTests(BaseEntregas):
    def test_produccion_no_sale_con_despachos(self):
        rosa = crear_empleado(self.gestion, "Rosa", "Prueba", porcentaje="0")
        Empleado.objects.filter(pk=rosa.pk).update(tipo=Empleado.Tipo.PRODUCCION)
        rosa.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, "producción"):
            servicios.agregar_item(rosa, self.hoy, self.paquete, Decimal("1"), self.gestion)

    def test_formulario_produccion_queda_sin_porcentaje(self):
        from personas.forms import EmpleadoForm

        datos = {"tipo": "PRODUCCION", "primer_nombre": "Rosa", "primer_apellido": "Prueba", "celular": "300"}
        form = EmpleadoForm(datos)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["porcentaje_ganancia"], 0)
        form = EmpleadoForm({**datos, "tipo": "REPARTIDOR"})
        self.assertFalse(form.is_valid())
        self.assertIn("porcentaje_ganancia", form.errors)

    def test_buscar_empleados_por_tipo(self):
        rosa = crear_empleado(self.gestion, "Rosa", "Prueba", porcentaje="0")
        Empleado.objects.filter(pk=rosa.pk).update(tipo=Empleado.Tipo.PRODUCCION)
        self.client.force_login(self.gestion)
        ids = {r["id"] for r in self.client.get(reverse("buscar_empleados"), {"tipo": "REPARTIDOR"}).json()["resultados"]}
        self.assertEqual(ids, {self.carlos.pk, self.juan.pk})


class VistasEntregasTests(BaseEntregas):
    HTMX = {"HTTP_HX_REQUEST": "true"}

    def setUp(self):
        self.client.force_login(self.gestion)

    def test_info_no_entra(self):
        cuenta = self.caso_b()
        self.client.force_login(crear_usuario(R.INFO))
        self.assertEqual(self.client.get(reverse("entregas")).status_code, 403)
        self.assertEqual(self.client.post(reverse("entrega_recibir"), {"cuentas": cuenta.pk}).status_code, 403)

    def test_pagina_muestra_el_caso_b(self):
        cuenta = self.caso_b()
        respuesta = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["cuenta"], cuenta)
        self.assertEqual(respuesta.context["a_recibir_pagando"], 44640)
        self.assertContains(respuesta, "$80.800")
        self.assertContains(respuesta, "Recibir cuenta del")

    def test_estado_de_cuenta_es_un_popup(self):
        cuenta = self.caso_b()
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        url = reverse("entregas_estado", args=[self.juan.pk])
        self.assertContains(pagina, url)
        self.assertNotContains(pagina, "Días por recibir y últimos recibidos")  # ya no va en la página
        popup = self.client.get(url, {"actual": cuenta.pk, "volver": reverse("entregas")}, **self.HTMX)
        self.assertEqual(popup.status_code, 200)
        self.assertTemplateUsed(popup, "componentes/modal.html")
        self.assertContains(popup, "Días por recibir y últimos recibidos")
        self.assertContains(popup, "$20.000")  # crédito por cobrar
        self.assertContains(popup, f"cuenta={cuenta.pk}")  # enlace al día de la deuda
        self.assertContains(popup, 'class="fila-activa"')
        # Sin HTMX es una página propia; un «volver» externo se ignora.
        pagina_popup = self.client.get(url, {"volver": "https://otro.sitio/"})
        self.assertEqual(pagina_popup.status_code, 200)
        self.assertNotContains(pagina_popup, "otro.sitio")

    def test_ficha_muestra_la_antiguedad_y_el_mes(self):
        hace_40 = self.hoy - timedelta(days=40)
        self.despachar(self.carlos, [(self.paquete, 5)], hace_40)
        pagina = self.client.get(reverse("entregas"), {"pestana": "todo"})
        self.assertContains(pagina, "Hace 40 días")
        self.assertContains(pagina, dateformat.format(hace_40, "D j b"))

    def test_elegir_un_dia_abre_este_dia_y_actualiza_el_navegador(self):
        ayer = self.hoy - timedelta(days=1)
        self.despachar(self.carlos, [(self.paquete, 5)], ayer)
        pagina = self.client.get(reverse("entregas"), **self.HTMX)
        # La tira y las flechas llevan a «Este día» de esa fecha (en «Todo pendiente» el día no cambia nada).
        self.assertContains(pagina, f'href="/entregas/?fecha={ayer.isoformat()}"')
        # El navegador de arriba (fuera de la zona que se recarga) viaja aparte para no quedar en otra fecha.
        self.assertContains(pagina, 'hx-select-oob="#mensajes,#navegador-entregas"')
        self.assertContains(pagina, 'id="navegador-entregas"')
        dia = self.client.get(reverse("entregas"), {"fecha": ayer.isoformat(), "pestana": "dia"})
        self.assertContains(dia, f'value="{ayer.isoformat()}"')
        self.assertEqual(dia.context["cuenta"].fecha, ayer)

    def test_estado_de_cuenta_permisos(self):
        self.client.force_login(crear_usuario(R.INFO))
        self.assertEqual(self.client.get(reverse("entregas_estado", args=[self.juan.pk])).status_code, 403)

    def test_pagar_ganancia_desde_el_estado_de_cuenta(self):
        cuenta = self.caso_b()
        entregas.recibir_cuentas([cuenta], ACUMULAR, 60800, EFECTIVO, self.gestion)
        popup = self.client.get(reverse("entregas_estado", args=[self.juan.pk]), {"volver": "/entregas/?cuenta=1"}, **self.HTMX)
        self.assertContains(popup, reverse("comision_pagar", args=[self.juan.pk]))
        self.assertContains(popup, "volver=/entregas/%3Fcuenta%3D1")

    def test_agregar_credito_abre_el_popup_de_en_reparto(self):
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(pagina, reverse("reparto_credito_nuevo", args=[cuenta.pk]))
        self.assertContains(pagina, "hx-include=\"[name^='devuelto_']\"")
        self.assertNotContains(pagina, 'class="form-credito"')
        # Las devoluciones escritas (sin guardar) cuentan para lo disponible del popup.
        url = reverse("reparto_credito_nuevo", args=[cuenta.pk])
        popup = self.client.get(url, {"volver": "/entregas/", f"devuelto_{item.pk}": "2"}, **self.HTMX)
        self.assertContains(popup, '"disponible": "8"')
        self.assertContains(popup, f'name="devuelto_{item.pk}" value="2"')

    def test_agregar_credito_guarda_tambien_las_devoluciones(self):
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        volver = reverse("entregas") + f"?cuenta={cuenta.pk}"
        respuesta = self.client.post(
            reverse("reparto_credito_nuevo", args=[cuenta.pk]),
            {"cliente": self.cliente.pk, "modo": "PRODUCTOS", f"cantidad_{item.pk}": "3", "detalle": "", "volver": volver, f"devuelto_{item.pk}": "2"},
            **self.HTMX,
        )
        self.assertEqual(respuesta["HX-Redirect"], volver)
        item.refresh_from_db()
        self.assertEqual(item.devuelto, 2)
        self.assertEqual(Credito.objects.get().valor, 3 * self.paquete.costo_unitario)

    def test_editar_credito_y_subir_devoluciones_a_la_vez(self):
        # 10 entregados, crédito A de 5. Devuelve 6 y baja A a 4: 6 + 4 = 10, cabe.
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        credito = entregas.agregar_credito(cuenta, self.cliente, 0, self.hoy, "", self.gestion, lineas={item.pk: Decimal("5")})
        url = reverse("reparto_credito_editar", args=[credito.pk])
        datos = {"cliente": self.cliente.pk, "modo": "PRODUCTOS", "detalle": "", "volver": "/entregas/", f"devuelto_{item.pk}": "6"}
        popup = self.client.get(url, {f"devuelto_{item.pk}": "6"}, **self.HTMX)
        self.assertContains(popup, '"disponible": "4"')
        # A en 5 no cabe con 6 devueltos: no se guarda nada.
        self.assertContains(self.client.post(url, {**datos, f"cantidad_{item.pk}": "5"}, **self.HTMX), "máximo 4")
        item.refresh_from_db()
        self.assertEqual(item.devuelto, 0)
        respuesta = self.client.post(url, {**datos, f"cantidad_{item.pk}": "4"}, **self.HTMX)
        self.assertEqual(respuesta["HX-Redirect"], "/entregas/")
        item.refresh_from_db()
        credito.refresh_from_db()
        self.assertEqual((item.devuelto, credito.items.get().cantidad), (6, 4))

    def test_credito_que_no_cabe_no_guarda_las_devoluciones(self):
        # 10 entregados, devuelve 8 → solo quedan 2: pedir 3 en crédito falla y no guarda nada.
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        respuesta = self.client.post(
            reverse("reparto_credito_nuevo", args=[cuenta.pk]),
            {"cliente": self.cliente.pk, "modo": "PRODUCTOS", f"cantidad_{item.pk}": "3", "detalle": "fiado", "volver": "/entregas/", f"devuelto_{item.pk}": "8"},
            **self.HTMX,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "máximo 2")
        self.assertContains(respuesta, 'value="fiado"')
        item.refresh_from_db()
        self.assertEqual(item.devuelto, 0)
        self.assertFalse(Credito.objects.exists())

    def test_recibir_desde_la_vista(self):
        cuenta = self.caso_b()
        respuesta = self.client.post(
            reverse("entrega_recibir"),
            {"cuentas": cuenta.pk, "modo": PAGAR, "medio": EFECTIVO},
        )
        self.assertEqual(respuesta.status_code, 302)
        cuenta.refresh_from_db()
        self.assertTrue(cuenta.recibida)
        mensajes = [str(m) for m in respuesta.wsgi_request._messages]
        self.assertTrue(any("Recibido $44.640." in m for m in mensajes))

    def test_recibir_con_error_vuelve_a_mostrar_la_cuenta(self):
        cuenta = self.caso_b()
        respuesta = self.client.post(
            reverse("entrega_recibir") + f"?cuenta={cuenta.pk}",
            {"cuentas": cuenta.pk, "modo": PAGAR, "medio": ""},
            **self.HTMX,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Elige el medio de pago")
        cuenta.refresh_from_db()
        self.assertFalse(cuenta.recibida)

    def test_cobrar_credito_lleva_al_dia_de_la_deuda(self):
        jueves = self.hoy - timedelta(days=2)
        cuenta = self.caso_b(jueves)
        entregas.recibir_cuentas([cuenta], PAGAR, 44640, EFECTIVO, self.gestion)
        # El enlace del crédito por cobrar abre el día de la deuda con su cuenta.
        respuesta = self.client.get(reverse("entregas"))
        enlace = f"fecha={jueves.isoformat()}&amp;cuenta={cuenta.pk}"
        self.assertContains(respuesta, enlace)
        respuesta = self.client.get(reverse("entregas"), {"fecha": jueves.isoformat(), "pestana": "dia", "cuenta": cuenta.pk})
        self.assertContains(respuesta, "Registrar pago")
        credito = Credito.objects.get()
        self.assertContains(self.client.get(reverse("credito_cobrar", args=[credito.pk])), "Medio del cobro")
        self.client.post(reverse("credito_cobrar", args=[credito.pk]), {"medio_pago": "TRANSFERENCIA"})
        credito.refresh_from_db()
        self.assertTrue(credito.pagado)
        self.assertEqual(credito.medio_pago, "TRANSFERENCIA")
        self.assertFalse(credito.cobrado_antes_de_entregar)

    def test_lista_de_creditos_por_cobrar(self):
        cuenta = self.caso_b(self.hoy - timedelta(days=2))
        self.despachar(self.juan, [(self.paquete, 35)], self.hoy - timedelta(days=1))
        for _ in range(9):
            entregas.agregar_credito(cuenta, self.cliente, 1000, cuenta.fecha, "", self.gestion)
        sin_cuenta = {"fecha": (self.hoy - timedelta(days=20)).isoformat(), "pestana": "dia"}
        for consulta in ({"cuenta": cuenta.pk}, {"juntos": self.juan.pk}, sin_cuenta):
            with self.subTest(consulta=consulta):
                respuesta = self.client.get(reverse("entregas"), consulta)
                self.assertContains(respuesta, 'id="titulo-creditos-cobrar"', count=1)
                self.assertContains(respuesta, 'class="creditos-cobrar__fila"', count=8)
                self.assertContains(respuesta, "Y 2 más. Búscalos por vendedor.")

    def test_recibir_juntos(self):
        jueves = self.caso_b(self.hoy - timedelta(days=2))
        viernes, _ = self.despachar(self.juan, [(self.paquete, 35)], self.hoy - timedelta(days=1))
        respuesta = self.client.get(reverse("entregas"), {"juntos": self.juan.pk})
        self.assertEqual(len(respuesta.context["juntas"]), 2)
        self.assertContains(respuesta, "Recibir los 2 días")
        self.client.post(
            reverse("entrega_recibir"),
            {"cuentas": [jueves.pk, viernes.pk], "modo": PAGAR, "medio": EFECTIVO},
        )
        self.assertEqual(Recepcion.objects.get().diferencia, 0)

    def test_pagar_comision_popup(self):
        cuenta = self.caso_b()
        entregas.recibir_cuentas([cuenta], ACUMULAR, 60800, EFECTIVO, self.gestion)
        url = reverse("comision_pagar", args=[self.juan.pk])
        self.assertContains(self.client.get(url, **self.HTMX), "16.160")
        respuesta = self.client.post(url, {"valor": "16.160", "volver": reverse("entregas")}, **self.HTMX)
        self.assertEqual(respuesta["HX-Redirect"], reverse("entregas"))
        self.assertEqual(entregas.saldo_comision(self.juan), 0)


class SinBotonAcumularTests(BaseEntregas):
    """La ganancia se paga en la entrega: no se elige (lo que no alcance queda en el saldo)."""

    def recibir(self, cuentas, monto, **extra):
        self.client.force_login(self.gestion)
        datos = {"cuentas": [c.pk for c in cuentas], "monto": str(monto), "medio": EFECTIVO, **extra}
        self.client.post(reverse("entrega_recibir"), datos)
        for cuenta in cuentas:
            cuenta.refresh_from_db()
            self.assertEqual((cuenta.estado, cuenta.comision_modo), (CuentaDia.Estado.RECIBIDA, PAGAR))

    def test_la_pantalla_no_deja_elegir(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(pagina, "Se la queda de lo cobrado.")
        self.assertNotContains(pagina, "Acumulado sin pagar")  # no hay nada de antes
        self.assertNotContains(pagina, 'name="modo" value=')
        self.assertNotContains(pagina, "Acumular<")

    def test_el_saldo_de_antes_se_muestra_si_lo_hay(self):
        anterior, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.hoy - timedelta(days=1))
        entregas.recibir_cuentas([anterior], ACUMULAR, 20000, EFECTIVO, self.gestion)
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.force_login(self.gestion)
        self.assertContains(self.client.get(reverse("entregas"), {"cuenta": cuenta.pk}), "Acumulado sin pagar: $4.000.")

    def test_un_envio_con_acumular_paga_hoy(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])  # $20.000, ganancia $4.000
        self.recibir([cuenta], 16000, modo="ACUMULAR")
        self.assertEqual(cuenta.dinero_esperado, 16000)
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)

    def test_si_no_alcanza_lo_que_falta_queda_en_el_saldo(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        entregas.agregar_credito(cuenta, self.cliente, 19000, self.hoy, "", self.gestion)  # cobró $1.000
        self.recibir([cuenta], 0)
        self.assertEqual(entregas.saldo_comision(self.carlos), 3000)

    def test_varios_dias_sin_suficiente_efectivo(self):
        ayer, _ = self.despachar(self.carlos, [(self.paquete, 10)], self.hoy - timedelta(days=1))
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        for cuenta in (ayer, hoy):
            entregas.agregar_credito(cuenta, self.cliente, 19000, cuenta.fecha, "", self.gestion)
        self.recibir([ayer, hoy], 0)  # cobró $2.000 de una ganancia de $8.000
        self.assertEqual(entregas.saldo_comision(self.carlos), 6000)


class SinMontoRecibidoTests(BaseEntregas):
    """No se escribe el monto: se recibe exactamente lo que debe entregar."""

    def setUp(self):
        self.cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])  # $20.000, debe entregar $16.000
        self.client.force_login(self.gestion)

    def recibir(self, **extra):
        datos = {"cuentas": self.cuenta.pk, "medio": EFECTIVO, **extra}
        respuesta = self.client.post(reverse("entrega_recibir"), datos, follow=True)
        self.cuenta.refresh_from_db()
        return respuesta

    def test_la_pantalla_no_pide_el_monto(self):
        pagina = self.client.get(reverse("entregas"), {"cuenta": self.cuenta.pk})
        self.assertContains(pagina, 'name="visto"')
        for texto in ('name="monto"', "Monto recibido", "Recibí exacto", "Diferencia"):
            self.assertNotContains(pagina, texto)

    def test_se_recibe_lo_calculado_aunque_llegue_otro_monto(self):
        self.recibir(monto="50.000", visto="16000")
        recepcion = self.cuenta.recepcion
        self.assertEqual((recepcion.monto_recibido, recepcion.diferencia, recepcion.monto_efectivo), (16000, 0, 16000))

    def test_si_la_cuenta_cambio_no_se_recibe(self):
        entregas.agregar_credito(self.cuenta, self.cliente, 5000, self.hoy, "", self.gestion)
        respuesta = self.recibir(visto="16000")
        self.assertContains(respuesta, "La cuenta cambió: ahora debe entregar $11.000")
        self.assertEqual(Recepcion.objects.count(), 0)

    def test_creditos_por_encima_de_lo_vendido_lo_explica(self):
        item = self.cuenta.despacho.items.get()
        entregas.agregar_credito(self.cuenta, self.cliente, 20000, self.hoy, "", self.gestion)
        respuesta = self.recibir(visto="-2000", **{f"devuelto_{item.pk}": "1"})
        self.assertContains(respuesta, "superan lo vendido")
        self.assertEqual(Recepcion.objects.count(), 0)

    def test_mixto_debe_sumar_lo_que_debe_entregar(self):
        respuesta = self.recibir(medio=Recepcion.Medio.MIXTO, efectivo="10.000", transferencia="5.000")
        self.assertContains(respuesta, "debe sumar lo que debe entregar")
        self.assertEqual(Recepcion.objects.count(), 0)
        self.recibir(medio=Recepcion.Medio.MIXTO, efectivo="10.000", transferencia="6.000")
        self.assertEqual(self.cuenta.recepcion.monto_recibido, 16000)


class ConfirmarRecibirTests(BaseEntregas):
    """Recibir una cuenta no tiene vuelta atrás: se pregunta antes, con el popup de la app."""

    def setUp(self):
        self.client.force_login(self.gestion)

    def test_un_dia_pregunta_antes_de_recibir(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(pagina, 'data-confirmar-titulo="Recibir cuenta"')
        self.assertContains(pagina, 'data-confirmar-boton="Sí, recibir"')
        self.assertContains(pagina, "ya no se puede editar")
        self.assertContains(pagina, "Solo el Super admin puede reabrirla.")

    def test_varios_dias_preguntan_en_plural(self):
        self.despachar(self.carlos, [(self.paquete, 10)], self.hoy - timedelta(days=1))
        self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.force_login(crear_usuario(R.SUPER_ADMIN, correo="super@ejemplo.test"))
        pagina = self.client.get(reverse("entregas"), {"juntos": self.carlos.pk})
        self.assertContains(pagina, 'data-confirmar-titulo="Recibir los 2 días"')
        self.assertContains(pagina, "las cuentas ya no se pueden editar")
        self.assertContains(pagina, "Solo tú, como Super admin, podrías reabrirlas.")

    def test_una_cuenta_recibida_no_pregunta(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.post(reverse("entrega_recibir"), {"cuentas": cuenta.pk, "medio": EFECTIVO})
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertNotContains(pagina, 'data-confirmar-boton="Sí, recibir"')


class HoraDeLosPagosTests(BaseEntregas):
    def setUp(self):
        self.client.force_login(self.gestion)

    def test_estado_de_cuenta_lista_los_pagos_de_ganancia_con_hora(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        url = reverse("entregas_estado", args=[self.carlos.pk])
        self.assertContains(self.client.get(url), "Todavía no se le ha pagado.")
        self.client.post(reverse("entrega_recibir"), {"cuentas": cuenta.pk, "medio": EFECTIVO})
        pagina = self.client.get(url)
        pago, = pagina.context["estado_pagos"]
        self.assertContains(pagina, "En la entrega del")
        self.assertContains(pagina, date_format(timezone.localtime(pago.creado_en), "g:i a"))

    def test_credito_cobrado_muestra_la_hora(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        credito = entregas.agregar_credito(cuenta, self.cliente, 2000, cuenta.fecha, "", self.gestion, cobrado_con=EFECTIVO)
        credito.refresh_from_db()
        hora = date_format(timezone.localtime(credito.pagado_en), "g:i a")
        self.assertContains(self.client.get(reverse("entregas"), {"cuenta": cuenta.pk}), f"a las {hora}")


class BotonRegistrarPagoTests(BaseEntregas):
    def test_en_la_cuenta_abierta_el_boton_dice_registrar_pago(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        credito = entregas.agregar_credito(cuenta, self.cliente, 5000, self.hoy, "", self.gestion)
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"cuenta": cuenta.pk})
        self.assertContains(pagina, "Registrar pago</button>")
        self.assertContains(pagina, reverse("credito_cobrar", args=[credito.pk]))
        self.assertNotContains(pagina, 'title="Marcar cobrado"')


class DevolucionesSinGuardarTests(BaseEntregas):
    """Lo devuelto viaja con «Registrar pago» y «Deshacer cobro»: recargar no lo pierde."""

    def setUp(self):
        self.cuenta, (self.item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        self.credito = entregas.agregar_credito(self.cuenta, self.cliente, 4000, self.hoy, "", self.gestion)
        self.client.force_login(self.gestion)
        self.campo = f"devuelto_{self.item.pk}"

    def devuelto(self):
        self.item.refresh_from_db()
        self.credito.refresh_from_db()
        return self.item.devuelto, self.credito.pagado

    def test_la_cuenta_abierta_ofrece_guardar_cambios(self):
        pagina = self.client.get(reverse("entregas"), {"cuenta": self.cuenta.pk})
        self.assertContains(pagina, "Guardar cambios</button>")
        self.assertContains(pagina, "data-sin-guardar")

    def test_registrar_pago_guarda_las_devoluciones(self):
        url = reverse("credito_cobrar", args=[self.credito.pk])
        popup = self.client.get(url, {self.campo: "2"}, HTTP_HX_REQUEST="true")
        self.assertContains(popup, f'name="{self.campo}" value="2"')
        self.client.post(url, {"medio_pago": EFECTIVO, self.campo: "2", "volver": "/entregas/"})
        self.assertEqual(self.devuelto(), (Decimal("2"), True))

    def test_una_devolucion_invalida_no_registra_el_cobro(self):
        url = reverse("credito_cobrar", args=[self.credito.pk])
        respuesta = self.client.post(url, {"medio_pago": EFECTIVO, self.campo: "50"}, HTTP_HX_REQUEST="true")
        self.assertContains(respuesta, "no se pueden devolver más")
        self.assertEqual(self.devuelto(), (Decimal("0"), False))

    def test_deshacer_cobro_guarda_las_devoluciones(self):
        entregas.cobrar_credito(self.credito, EFECTIVO, self.gestion)
        self.client.post(reverse("credito_deshacer_cobro", args=[self.credito.pk]), {self.campo: "3", "volver": "/entregas/"})
        self.assertEqual(self.devuelto(), (Decimal("3"), False))


class AvisosEmergentesTests(BaseEntregas):
    """Los mensajes del servidor llevan su tipo: de él salen el color y la duración de la tira."""

    def test_guardar_sin_cambios_es_informacion_y_con_cambios_es_exito(self):
        cuenta, (item,) = self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.force_login(self.gestion)
        url = reverse("entrega_devoluciones", args=[cuenta.pk])
        for cantidad, tipo in (("0", "info"), ("2", "success")):
            pagina = self.client.post(url, {f"devuelto_{item.pk}": cantidad}, follow=True)
            self.assertContains(pagina, f"alerta alerta--{tipo}")
        self.assertContains(pagina, 'id="plantilla-tira"')


class HallazgosDeRevisionTests(BaseEntregas):
    def test_no_se_quita_una_linea_con_devoluciones(self):
        cuenta, (paquetes, masa) = self.despachar(self.carlos, [(self.paquete, 10), (self.masa, 2)])
        entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("3")}, self.gestion)
        with self.assertRaisesMessage(ValidationError, "no se puede quitar"):
            servicios.editar_despacho(cuenta.despacho, self.carlos, self.hoy, [(masa.pk, self.masa, Decimal("2"))], "", self.gestion)

    def test_todo_a_credito_entrega_cero_y_su_ganancia_se_acumula(self):
        """Caso del 21 dic: 5 paquetes a $2.000 = $10.000, todo a crédito, 20%.

        Cobró $0, su ganancia es $2.000 (la venta se hizo). Con «Pagar hoy» no alcanza: entrega $0,
        se queda $0 y los $2.000 quedan acumulados para pagarle después.
        """
        cuenta, (paquetes,) = self.despachar(self.carlos, [(self.paquete, 5)])
        entregas.agregar_credito(cuenta, self.cliente, 0, self.hoy, "", self.gestion, lineas={paquetes.pk: Decimal("5")})
        t = entregas.totales(cuenta)
        self.assertEqual((t.vendido, t.creditos, t.cobrado, t.comision), (10000, 10000, 0, 2000))
        self.assertEqual((t.pagada_hoy(PAGAR), t.acumulada(PAGAR), t.dinero_a_recibir(PAGAR)), (0, 2000, 0))
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 0, EFECTIVO, self.gestion)
        self.assertEqual((recepcion.dinero_esperado, recepcion.diferencia), (0, 0))
        self.assertEqual(entregas.saldo_comision(self.carlos), 2000)
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"pestana": "dia", "cuenta": cuenta.pk})
        self.assertContains(pagina, "Quedó acumulada para pagarle después")
        self.assertContains(pagina, "Debía entregar")

    def test_lo_cobrado_alcanza_solo_para_parte_de_la_ganancia(self):
        # $10.000 vendido, $9.000 a crédito → cobró $1.000; ganancia $2.000: se queda $1.000 y acumula $1.000.
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        entregas.agregar_credito(cuenta, self.cliente, 9000, self.hoy, "", self.gestion)
        t = entregas.totales(cuenta)
        self.assertEqual((t.cobrado, t.pagada_hoy(PAGAR), t.acumulada(PAGAR), t.dinero_a_recibir(PAGAR)), (1000, 1000, 1000, 0))
        entregas.recibir_cuentas([cuenta], PAGAR, 0, EFECTIVO, self.gestion)
        self.assertEqual(entregas.saldo_comision(self.carlos), 1000)
        pagadas = ComisionMovimiento.objects.filter(cuenta=cuenta, tipo=ComisionMovimiento.Tipo.PAGADA)
        self.assertEqual(list(pagadas.values_list("valor", flat=True)), [1000])

    def test_dias_juntos_la_ganancia_sale_de_todo_lo_cobrado(self):
        # Día 1: $10.000 todo a crédito (ganancia $2.000). Día 2: $20.000 sin crédito (ganancia $4.000).
        # Juntos cobró $20.000: se queda los $6.000 y entrega $14.000; no queda nada acumulado.
        dia1, _ = self.despachar(self.carlos, [(self.paquete, 5)], self.hoy - timedelta(days=1))
        entregas.agregar_credito(dia1, self.cliente, 10000, dia1.fecha, "", self.gestion)
        dia2, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        recepcion = entregas.recibir_cuentas([dia1, dia2], PAGAR, 14000, EFECTIVO, self.gestion)
        self.assertEqual((recepcion.dinero_esperado, recepcion.diferencia), (14000, 0))
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"fecha": dia1.fecha.isoformat(), "pestana": "dia", "cuenta": dia1.pk})
        self.assertContains(pagina, "Se la quedó de lo cobrado")
        self.assertNotContains(pagina, "Quedó acumulada")

    def test_error_al_recibir_deja_la_direccion_de_entregas(self):
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        self.client.force_login(self.gestion)
        respuesta = self.client.post(
            f"{reverse('entrega_recibir')}?cuenta={cuenta.pk}", {"cuentas": cuenta.pk, "modo": PAGAR, "medio": ""},
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(respuesta, "Elige el medio de pago")
        self.assertEqual(respuesta["HX-Replace-Url"], f"{reverse('entregas')}?cuenta={cuenta.pk}")

    def test_despachar_con_htmx_recarga_completa(self):
        items = servicios.agregar_item(self.carlos, self.hoy, self.paquete, Decimal(2), self.gestion)
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("despacho_despachar", args=[items.despacho.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(respuesta["HX-Redirect"], reverse("despachos"))

    def test_ejemplo_de_20_mil_con_10_mil_a_credito(self):
        # 10 paquetes = $20.000; $10.000 a crédito → cobró $10.000; 20% de $20.000 = $4.000 → entrega $6.000.
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        entregas.agregar_credito(cuenta, self.cliente, 10000, self.hoy, "", self.gestion)
        t = entregas.totales(cuenta)
        self.assertEqual((t.cobrado, t.comision, t.pagada_hoy(PAGAR), t.dinero_a_recibir(PAGAR)), (10000, 4000, 4000, 6000))
        self.assertEqual(entregas.recibir_cuentas([cuenta], PAGAR, 6000, EFECTIVO, self.gestion).diferencia, 0)
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)

    def test_devuelto_enorme_no_rompe(self):
        with self.assertRaises(ValidationError):
            entregas.leer_devuelto("1e30")
        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("entrega_recibir"), {"cuentas": cuenta.pk, f"devuelto_{_[0].pk}": "1e999999", "modo": PAGAR, "monto": "0", "medio": EFECTIVO})
        self.assertEqual(respuesta.status_code, 200)

    def test_no_pasa_a_produccion_con_cuentas_pendientes(self):
        from personas.forms import EmpleadoForm

        self.despachar(self.juan, [(self.paquete, 5)])
        datos = {"tipo": "PRODUCCION", "primer_nombre": "Juan Carlos", "primer_apellido": "Prueba", "celular": "300", "porcentaje_ganancia": "20"}
        form = EmpleadoForm(datos, instance=self.juan, puede_cambiar_porcentaje=True)
        self.assertFalse(form.is_valid())
        self.assertIn("cuentas sin recibir", str(form.errors["tipo"]))

    def test_pedido_a_cuenta_recibida_explica_que_hacer(self):
        from operacion.models import Pedido

        cuenta, _ = self.despachar(self.carlos, [(self.paquete, 1)])
        entregas.recibir_cuentas([cuenta], PAGAR, 1600, EFECTIVO, self.gestion)
        pedido = Pedido(producto=self.masa, cantidad=Decimal("2"), fecha_entrega=self.hoy, hora_entrega="08:00", cliente=self.cliente, empleado=self.carlos)
        pedido.registrar_autor(self.gestion)
        pedido.save()
        with self.assertRaisesMessage(ValidationError, "otro repartidor"):
            servicios.entregar_al_empleado(pedido, self.gestion)
        pedido.refresh_from_db()
        self.assertTrue(pedido.activo)

    def test_volver_de_pagar_comision_no_es_una_url_post(self):
        cuenta = self.caso_b()
        entregas.recibir_cuentas([cuenta], ACUMULAR, 60800, EFECTIVO, self.gestion)
        otra, _ = self.despachar(self.juan, [(self.paquete, 5)], self.hoy - timedelta(days=1))
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("entrega_recibir") + f"?cuenta={otra.pk}", {"cuentas": otra.pk, "modo": PAGAR, "medio": ""})
        self.assertContains(respuesta, "Recibir el dinero")  # la página con el error
        self.assertContains(respuesta, "volver=")
        self.assertNotContains(respuesta, "volver=/entregas/recibir")
        self.assertNotContains(respuesta, "volver=%2Fentregas%2Frecibir")


class CobroCreditosAnterioresTests(BaseEntregas):
    """El repartidor trae cobrado un crédito de un día ya recibido: solo su valor, sin comisión."""

    HTMX = {"HTTP_HX_REQUEST": "true"}

    def dia_recibido(self, empleado, valores, dias_atras=1):
        """Un día ya recibido de 5 paquetes ($10.000) con créditos por estos valores, sin pagar."""
        cuenta, _ = self.despachar(empleado, [(self.paquete, 5)], self.hoy - timedelta(days=dias_atras))
        creditos = [entregas.agregar_credito(cuenta, self.cliente, v, cuenta.fecha, "", self.gestion) for v in valores]
        t = entregas.totales(cuenta)
        entregas.recibir_cuentas([cuenta], PAGAR, t.dinero_a_recibir(PAGAR), EFECTIVO, self.gestion)
        return creditos

    def test_suma_solo_el_valor_y_lo_deja_pagado(self):
        (anterior,) = self.dia_recibido(self.carlos, [4000])
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])  # $20.000, ganancia $4.000 → entrega $16.000
        recepcion = entregas.recibir_cuentas([hoy], PAGAR, 20000, EFECTIVO, self.gestion, creditos=[anterior.pk])
        self.assertEqual((recepcion.dinero_esperado, recepcion.total_creditos_cobrados, recepcion.diferencia), (20000, 4000, 0))
        hoy.refresh_from_db()
        self.assertEqual((hoy.dinero_esperado, hoy.comision), (16000, 4000))  # el día no cambia: sin comisión extra
        anterior.refresh_from_db()
        self.assertTrue(anterior.pagado)
        self.assertEqual((anterior.cobrado_en, anterior.medio_pago, anterior.pagado_por), (recepcion, "EFECTIVO", self.gestion))
        self.assertEqual(entregas.saldo_comision(self.carlos), 0)

    def test_solo_los_marcados_quedan_pagados(self):
        a, b, c = self.dia_recibido(self.carlos, [1000, 2000, 3000])
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        entregas.recibir_cuentas([hoy], PAGAR, 18000, EFECTIVO, self.gestion, creditos=[b.pk])
        estados = {cr.pk: cr.pagado for cr in Credito.objects.filter(pk__in=[a.pk, b.pk, c.pk])}
        self.assertEqual(estados, {a.pk: False, b.pk: True, c.pk: False})
        # Los otros dos vuelven a salir en la próxima entrega de Carlos y siguen por cobrar.
        manana, _ = self.despachar(self.carlos, [(self.paquete, 5)], self.hoy + timedelta(days=1))
        self.assertEqual(list(entregas.creditos_para_cobrar_en_entrega(self.carlos, [manana])), [a, c])
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"cuenta": manana.pk})
        self.assertContains(pagina, "¿Trae pago de créditos anteriores?")
        self.assertEqual([cr.pk for cr in pagina.context["creditos_anteriores"]], [a.pk, c.pk])

    def test_rechaza_creditos_que_no_corresponden(self):
        (de_juan,) = self.dia_recibido(self.juan, [3000])
        (pagado,) = self.dia_recibido(self.carlos, [2000], dias_atras=2)
        entregas.cobrar_credito(pagado, "EFECTIVO", self.gestion)
        sin_recibir, _ = self.despachar(self.carlos, [(self.paquete, 5)], self.hoy - timedelta(days=1))
        pendiente = entregas.agregar_credito(sin_recibir, self.cliente, 1000, sin_recibir.fecha, "", self.gestion)
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        propio = entregas.agregar_credito(hoy, self.cliente, 1000, self.hoy, "", self.gestion)
        for credito, mensaje in ((de_juan, "otro repartidor"), (pagado, "ya estaba cobrado"),
                                 (pendiente, "todavía no se ha recibido"), (propio, "todavía no se ha recibido")):
            with self.subTest(mensaje), self.assertRaisesMessage(ValidationError, mensaje):
                entregas.recibir_cuentas([hoy], PAGAR, 0, EFECTIVO, self.gestion, creditos=[credito.pk])
        self.assertNotIn(pendiente, entregas.creditos_para_cobrar_en_entrega(self.carlos, [hoy]))

    def test_si_falla_no_cambia_ningun_credito(self):
        (bueno,) = self.dia_recibido(self.carlos, [4000])
        (de_juan,) = self.dia_recibido(self.juan, [3000])
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        with self.assertRaises(ValidationError):
            entregas.recibir_cuentas([hoy], PAGAR, 20000, EFECTIVO, self.gestion, creditos=[bueno.pk, de_juan.pk])
        bueno.refresh_from_db()
        hoy.refresh_from_db()
        self.assertFalse(bueno.pagado)
        self.assertFalse(hoy.recibida)

    def test_dias_juntos_y_pago_mixto(self):
        (anterior,) = self.dia_recibido(self.carlos, [4000], dias_atras=3)
        dia1, _ = self.despachar(self.carlos, [(self.paquete, 5)], self.hoy - timedelta(days=1))
        dia2, _ = self.despachar(self.carlos, [(self.paquete, 5)])
        # $20.000 vendido, ganancia $4.000 → $16.000 + $4.000 del crédito = $20.000.
        recepcion = entregas.recibir_cuentas([dia1, dia2], PAGAR, 20000, Recepcion.Medio.MIXTO, self.gestion,
                                             efectivo=15000, transferencia=5000, creditos=[anterior.pk])
        self.assertEqual((recepcion.dinero_esperado, recepcion.diferencia), (20000, 0))
        anterior.refresh_from_db()
        self.assertEqual((anterior.pagado, anterior.medio_pago, anterior.cobrado_en), (True, "", recepcion))

    def test_desde_la_vista(self):
        (anterior,) = self.dia_recibido(self.carlos, [4000])
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.force_login(self.gestion)
        url = reverse("entrega_recibir") + f"?cuenta={hoy.pk}"
        # Sin medio de pago: error, el crédito sigue marcado en pantalla y sin pagar.
        error = self.client.post(url, {"cuentas": hoy.pk, "modo": PAGAR, "medio": "", "cobrar_credito": anterior.pk})
        self.assertContains(error, f'value="{anterior.pk}" x-model="cobrar" checked')
        anterior.refresh_from_db()
        self.assertFalse(anterior.pagado)
        self.client.post(url, {"cuentas": hoy.pk, "modo": PAGAR, "medio": EFECTIVO, "cobrar_credito": anterior.pk})
        anterior.refresh_from_db()
        self.assertTrue(anterior.pagado)
        # Trazabilidad: en la cuenta recibida de hoy y en el día de la deuda.
        hoy_pagina = self.client.get(reverse("entregas"), {"fecha": self.hoy.isoformat(), "pestana": "dia", "cuenta": hoy.pk})
        self.assertContains(hoy_pagina, "Créditos anteriores que trajo")
        deuda = self.client.get(reverse("entregas"), {"fecha": anterior.cuenta.fecha.isoformat(), "pestana": "dia", "cuenta": anterior.cuenta_id})
        self.assertContains(deuda, "Cobrado en la entrega del")

    def test_un_id_raro_no_rompe_la_pagina(self):
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.force_login(self.gestion)
        url = reverse("entrega_recibir") + f"?cuenta={hoy.pk}"
        # Con error (sin medio) se vuelve a mostrar la página; bien enviado, se recibe.
        for medio, codigo in (("", 200), (EFECTIVO, 302)):
            respuesta = self.client.post(url, {"cuentas": hoy.pk, "medio": medio, "cobrar_credito": "²"})
            self.assertEqual(respuesta.status_code, codigo)

    def test_sin_creditos_anteriores_no_sale_el_bloque(self):
        hoy, _ = self.despachar(self.carlos, [(self.paquete, 10)])
        self.client.force_login(self.gestion)
        self.assertNotContains(self.client.get(reverse("entregas"), {"cuenta": hoy.pk}), "¿Trae pago de créditos anteriores?")


class RecibirSinTransaccionTests(TransactionTestCase):
    """Como en el servidor real: sin la transacción que TestCase pone alrededor de cada test."""

    def test_recibir_abre_su_propia_transaccion(self):
        gestion = crear_usuario(R.GESTION)
        paquete = crear_producto(gestion)
        carlos = crear_empleado(gestion)
        item = servicios.agregar_item(carlos, timezone.localdate(), paquete, Decimal(5), gestion)
        servicios.despachar(item.despacho, gestion)
        cuenta = CuentaDia.objects.get(despacho=item.despacho)
        recepcion = entregas.recibir_cuentas([cuenta], PAGAR, 8000, EFECTIVO, gestion)
        self.assertEqual(recepcion.diferencia, 0)
