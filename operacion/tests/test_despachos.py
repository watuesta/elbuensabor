from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Producto
from core.tests.utils import crear_usuario
from operacion import servicios
from operacion.models import Despacho, DespachoItem
from usuarios.models import Usuario

from .utils import crear_empleado, crear_producto

R = Usuario.Rol


class ServiciosDespachoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)
        cls.paquete = crear_producto(cls.gestion)
        cls.masa = crear_producto(cls.gestion, "MASA AMARILLA SIN SAL KG", Producto.Tipo.MASA, 1800)
        cls.hoy = timezone.localdate()

    def agregar(self, producto, cantidad, empleado=None, fecha=None):
        return servicios.agregar_item(
            empleado or self.carlos, fecha or self.hoy, producto, Decimal(cantidad), self.gestion
        )

    def test_despacho_de_carlos_del_mockup(self):
        self.agregar(self.paquete, 50)
        self.agregar(self.masa, 10)
        self.agregar(self.masa, 5)
        despacho = Despacho.objects.get()
        self.assertEqual([i.total for i in despacho.items.all()], [100000, 18000, 9000])
        self.assertEqual(despacho.total, 127000)
        self.assertEqual(despacho.creado_por, self.gestion)
        self.assertEqual(despacho.items.first().creado_por, self.gestion)

    def test_un_despacho_por_empleado_y_dia(self):
        self.agregar(self.paquete, 1)
        self.agregar(self.masa, 1)
        self.agregar(self.masa, 1, fecha=self.hoy - timedelta(days=1))
        self.assertEqual(Despacho.objects.count(), 2)

    def test_precio_queda_guardado_en_la_linea(self):
        item = self.agregar(self.paquete, 10)
        self.paquete.costo_unitario = 2500
        self.paquete.save()
        item.refresh_from_db()
        self.assertEqual((item.precio_unitario, item.total), (2000, 20000))
        servicios.cambiar_cantidad(item, Decimal("11"), self.gestion)
        self.assertEqual(item.total, 22000)  # conserva el precio de cuando se registró

    def test_producto_sin_costo(self):
        sin_costo = crear_producto(self.gestion, "MASA BLANCA POR KG", Producto.Tipo.MASA, None)
        with self.assertRaisesMessage(ValidationError, "no tiene costo"):
            self.agregar(sin_costo, 1)

    def test_total_de_linea_demasiado_grande(self):
        caro = crear_producto(self.gestion, "PRODUCTO CARO", Producto.Tipo.MASA, 2_000_000_000)
        with self.assertRaisesMessage(ValidationError, "demasiado grande"):
            self.agregar(caro, 2)

    def test_leer_cantidad(self):
        self.assertEqual(servicios.leer_cantidad("2,5"), Decimal("2.5"))
        self.assertEqual(servicios.leer_cantidad(" 10 "), Decimal("10"))
        for malo in ["0", "-1", "abc", "", "1.234", "NaN"]:
            with self.subTest(malo=malo), self.assertRaises(ValidationError):
                servicios.leer_cantidad(malo)

    def test_despachar(self):
        item = self.agregar(self.paquete, 50)
        otro = crear_usuario(R.ADMIN)
        despacho = servicios.despachar(item.despacho, otro)
        self.assertEqual(despacho.estado, Despacho.Estado.EN_REPARTO)
        self.assertEqual(despacho.despachado_por, otro)
        self.assertIsNotNone(despacho.despachado_en)

    def test_no_despacha_vacio_ni_dos_veces(self):
        vacio = Despacho(empleado=self.carlos, fecha=self.hoy)
        vacio.registrar_autor(self.gestion)
        vacio.save()
        with self.assertRaisesMessage(ValidationError, "al menos un producto"):
            servicios.despachar(vacio, self.gestion)
        self.agregar(self.paquete, 1)
        servicios.despachar(vacio, self.gestion)
        with self.assertRaises(ValidationError):
            servicios.despachar(vacio, self.gestion)

    def test_despues_de_despachar_solo_se_edita_con_el_popup(self):
        item = self.agregar(self.paquete, 50)
        servicios.despachar(item.despacho, self.gestion)
        item.refresh_from_db()
        for accion in (
            lambda: self.agregar(self.masa, 1),
            lambda: servicios.cambiar_cantidad(item, Decimal("1"), self.gestion),
            lambda: servicios.quitar_item(item, self.gestion),
        ):
            with self.assertRaisesMessage(ValidationError, "Editar despacho"):
                accion()

    def test_calendario_puede_sumar_a_un_despacho_que_ya_salio(self):
        item = self.agregar(self.paquete, 50)
        servicios.despachar(item.despacho, self.gestion)
        servicios.agregar_item(
            self.carlos, self.hoy, self.masa, Decimal("5"), self.gestion, origen=DespachoItem.Origen.CALENDARIO
        )
        self.assertEqual(item.despacho.items.count(), 2)

    def test_editar_despacho_con_motivo(self):
        paquetes = self.agregar(self.paquete, 50)
        masa = self.agregar(self.masa, 10)
        despacho = servicios.despachar(paquetes.despacho, self.gestion)
        self.paquete.costo_unitario = 2200
        self.paquete.save()
        admin = crear_usuario(R.ADMIN)
        servicios.editar_despacho(
            despacho,
            self.carlos,
            self.hoy,
            [(paquetes.pk, self.paquete, Decimal("45")), (None, self.masa, Decimal("3"))],
            "Se devolvieron 5 paquetes",
            admin,
        )
        items = list(despacho.items.order_by("pk"))
        self.assertEqual([(i.producto, i.cantidad, i.total) for i in items], [
            (self.paquete, Decimal("45"), 90000),  # conserva el precio de $2.000
            (self.masa, Decimal("3"), 5400),
        ])
        self.assertFalse(DespachoItem.objects.filter(pk=masa.pk).exists())
        self.assertEqual(items[0].actualizado_por, admin)
        historial = items[0].history.first()
        self.assertEqual(historial.history_change_reason, "Se devolvieron 5 paquetes")
        borrado = DespachoItem.history.filter(id=masa.pk, history_type="-").get()
        self.assertEqual(borrado.history_change_reason, "Se devolvieron 5 paquetes")

    def test_editar_cambiando_producto_toma_el_precio_actual(self):
        item = self.agregar(self.paquete, 10)
        servicios.editar_despacho(item.despacho, self.carlos, self.hoy, [(item.pk, self.masa, Decimal("10"))], "", self.gestion)
        item.refresh_from_db()
        self.assertEqual((item.producto, item.precio_unitario, item.total), (self.masa, 1800, 18000))

    def test_editar_a_empleado_que_ya_tiene_despacho_ese_dia(self):
        juan = crear_empleado(self.gestion, "Juan", "Prueba")
        item = self.agregar(self.paquete, 1)
        self.agregar(self.paquete, 1, empleado=juan)
        with self.assertRaisesMessage(ValidationError, "ya tiene un despacho ese día"):
            servicios.editar_despacho(item.despacho, juan, self.hoy, [(item.pk, self.paquete, Decimal("1"))], "", self.gestion)

    def test_editar_sin_productos(self):
        item = self.agregar(self.paquete, 1)
        with self.assertRaises(ValidationError):
            servicios.editar_despacho(item.despacho, self.carlos, self.hoy, [], "", self.gestion)


class VistasDespachoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.info = crear_usuario(R.INFO)
        cls.carlos = crear_empleado(cls.gestion)
        cls.paquete = crear_producto(cls.gestion)
        cls.masa = crear_producto(cls.gestion, "MASA AMARILLA SIN SAL KG", Producto.Tipo.MASA, 1800)

    def setUp(self):
        self.client.force_login(self.gestion)

    def test_la_x_del_empleado_no_quita_el_despacho(self):
        datos = {"empleado": self.carlos.pk}
        self.assertContains(self.client.get(reverse("despachos"), datos), "soloBorrar: true")
        # En las listas filtradas la x sí quita el filtro.
        en_reparto = self.client.get(reverse("en_reparto"), datos)
        self.assertNotContains(en_reparto, "soloBorrar: true")
        self.assertEqual(self.client.get(reverse("en_reparto"), {"empleado": ""}).status_code, 200)

    def test_flujo_agregar_y_despachar(self):
        url = reverse("despacho_agregar")
        respuesta = self.client.post(url, {"empleado": self.carlos.pk, "producto": self.paquete.pk, "cantidad": "50"})
        self.assertRedirects(respuesta, f"{reverse('despachos')}?empleado={self.carlos.pk}")
        self.client.post(url, {"empleado": self.carlos.pk, "producto_frecuente": self.masa.pk, "cantidad": "10"})
        pagina = self.client.get(reverse("despachos"), {"empleado": self.carlos.pk})
        self.assertContains(pagina, "$118.000")
        self.assertContains(pagina, "$23.600")  # A pagar (20%)
        self.assertContains(pagina, "2 productos listos para entregar")
        despacho = Despacho.objects.get()
        respuesta = self.client.post(reverse("despacho_despachar", args=[despacho.pk]))
        # Despachado: la vista queda limpia (sin empleado elegido) y el mensaje dice dónde verlo.
        self.assertRedirects(respuesta, reverse("despachos"), fetch_redirect_response=False)
        mensaje = self.client.get(reverse("despachos"))
        self.assertContains(mensaje, "Despacho de Carlos Prueba creado por $118.000")
        self.assertContains(mensaje, "En reparto")
        # Con HTMX (barra «Despachar») es una recarga completa, para limpiar también el filtro de fecha.
        despacho.refresh_from_db()
        self.assertEqual(despacho.estado, Despacho.Estado.EN_REPARTO)
        self.assertContains(self.client.get(reverse("despachos"), {"empleado": self.carlos.pk}), "Editar despacho")

    def test_errores_se_muestran_como_mensaje(self):
        respuesta = self.client.post(
            reverse("despacho_agregar"), {"empleado": self.carlos.pk, "producto": self.paquete.pk, "cantidad": "0"}, follow=True
        )
        self.assertContains(respuesta, "mayor que cero")
        respuesta = self.client.post(reverse("despacho_agregar"), {"empleado": self.carlos.pk, "cantidad": "1"}, follow=True)
        self.assertContains(respuesta, "Elige un producto")
        self.assertFalse(DespachoItem.objects.exists())

    def test_cambiar_y_quitar(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        self.client.post(reverse("despacho_item_cantidad", args=[item.pk]), {"cantidad": "40"})
        item.refresh_from_db()
        self.assertEqual(item.total, 80000)
        self.client.post(reverse("despacho_item_quitar", args=[item.pk]))
        self.assertFalse(DespachoItem.objects.exists())

    def test_popup_editar_con_htmx(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        despacho = servicios.despachar(item.despacho, self.gestion)
        url = reverse("despacho_editar", args=[despacho.pk])
        popup = self.client.get(url, HTTP_HX_REQUEST="true")
        self.assertContains(popup, "Editar despacho")
        self.assertNotContains(popup, "<html")  # solo el popup
        self.assertContains(self.client.get(url), "<html")  # sin HTMX, página completa
        respuesta = self.client.post(
            url,
            {
                "empleado": self.carlos.pk,
                "fecha": despacho.fecha.isoformat(),
                "item": [item.pk, ""],
                "producto": [self.paquete.pk, self.masa.pk],
                "cantidad": ["48", "2,5"],
                "motivo": "Ajuste",
                "volver": "/en-reparto/",
            },
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(respuesta["HX-Redirect"], "/en-reparto/")
        self.assertEqual(despacho.total, 96000 + 4500)

    def test_popup_editar_muestra_errores(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        url = reverse("despacho_editar", args=[item.despacho.pk])
        respuesta = self.client.post(
            url,
            {"empleado": self.carlos.pk, "fecha": item.despacho.fecha.isoformat(), "item": [item.pk], "producto": [""], "cantidad": ["1"]},
            HTTP_HX_REQUEST="true",
        )
        # 200: htmx no reemplaza el popup con respuestas 4xx y el error no se vería.
        self.assertContains(respuesta, "Elige un producto en cada fila")

    def test_popup_con_error_conserva_lo_escrito(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        juan = crear_empleado(self.gestion, "Juan")
        respuesta = self.client.post(
            reverse("despacho_editar", args=[item.despacho.pk]),
            {
                "empleado": juan.pk,
                "fecha": "2026-01-02",
                "item": [item.pk, ""],
                "producto": [self.paquete.pk, ""],
                "cantidad": ["33", "7"],
                "motivo": "Prueba",
            },
            HTTP_HX_REQUEST="true",
        )
        filas = respuesta.context["filas_js"]
        self.assertEqual([f["cantidad"] for f in filas], ["33", "7"])
        self.assertEqual(respuesta.context["empleado_sel"], juan)
        self.assertContains(respuesta, 'value="2026-01-02"')
        self.assertContains(respuesta, "Prueba")

    def test_motivo_demasiado_largo(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        respuesta = self.client.post(
            reverse("despacho_editar", args=[item.despacho.pk]),
            {"empleado": self.carlos.pk, "fecha": item.despacho.fecha.isoformat(), "item": [item.pk],
             "producto": [self.paquete.pk], "cantidad": ["40"], "motivo": "x" * 101},
            HTTP_HX_REQUEST="true",
        )
        self.assertContains(respuesta, "máximo 100 caracteres")
        item.refresh_from_db()
        self.assertEqual(item.cantidad, Decimal("50"))

    def test_volver_solo_acepta_rutas_de_la_app(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        pk = item.despacho.pk
        for malo in ["https://evil.example/", "javascript:alert(1)", "//evil.example/x"]:
            with self.subTest(volver=malo):
                pagina = self.client.get(reverse("despacho_ver", args=[pk]), {"volver": malo})
                self.assertNotContains(pagina, malo)
                respuesta = self.client.post(
                    reverse("despacho_editar", args=[pk]),
                    {"empleado": self.carlos.pk, "fecha": item.despacho.fecha.isoformat(), "item": [item.pk],
                     "producto": [self.paquete.pk], "cantidad": ["50"], "volver": malo},
                )
                self.assertTrue(respuesta["Location"].startswith("/despachos/"))

    def test_ids_raros_no_rompen_la_pagina(self):
        self.assertEqual(self.client.get(reverse("despachos"), {"empleado": "abc"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("en_reparto"), {"empleado": "x"}).status_code, 200)
        respuesta = self.client.post(
            reverse("despacho_agregar"), {"empleado": self.carlos.pk, "producto_frecuente": "foo", "cantidad": "1"}, follow=True
        )
        self.assertContains(respuesta, "Elige un producto")
        self.assertEqual(self.client.post(reverse("despacho_agregar"), {"empleado": "zz"}).status_code, 404)

    def test_cantidad_enorme_es_un_mensaje(self):
        for cantidad in ["1000000", "99999999"]:
            respuesta = self.client.post(
                reverse("despacho_agregar"), {"empleado": self.carlos.pk, "producto": self.paquete.pk, "cantidad": cantidad}, follow=True
            )
            self.assertContains(respuesta, "cantidad máxima")
        self.assertFalse(DespachoItem.objects.exists())

    def test_ver_despacho(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        respuesta = self.client.get(reverse("despacho_ver", args=[item.despacho.pk]), HTTP_HX_REQUEST="true")
        self.assertContains(respuesta, "Detalle del despacho")
        self.assertContains(respuesta, "$100.000")
        self.assertContains(respuesta, "$20.000")  # a pagar 20%

    def test_en_reparto_muestra_el_apodo(self):
        sin_apodo = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("5"), self.gestion)
        servicios.despachar(sin_apodo.despacho, self.gestion)
        self.assertNotContains(self.client.get(reverse("en_reparto")), 'pastilla--apodo" title="Apodo">')  # la del buscador es compacta
        self.carlos.apodo = "Memín"
        self.carlos.save()
        pagina = self.client.get(reverse("en_reparto"))
        self.assertContains(pagina, '<span class="pastilla pastilla--apodo" title="Apodo">Memín</span>', html=True)

    def test_en_reparto_no_muestra_el_porcentaje(self):
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("50"), self.gestion)
        servicios.agregar_item(crear_empleado(self.gestion, "Juan"), timezone.localdate(), self.masa, Decimal("8"), self.gestion)
        servicios.despachar(item.despacho, self.gestion)
        pagina = self.client.get(reverse("en_reparto"))
        self.assertContains(pagina, "Carlos Prueba")
        self.assertNotContains(pagina, "Juan Prueba")  # todavía no se despacha
        self.assertContains(pagina, "$100.000")
        self.assertNotContains(pagina, "20%")
        self.assertNotContains(pagina, "Comisión")
        self.assertNotContains(pagina, "pagar")
        self.assertContains(pagina, reverse("despacho_editar", args=[item.despacho.pk]))
        self.assertContains(pagina, "Editar despacho")

    def test_info_no_entra(self):
        self.client.force_login(self.info)
        # Info sí ve En reparto (sin el detalle); Despachos no.
        self.assertEqual(self.client.get(reverse("despachos")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("despacho_agregar"), {"empleado": self.carlos.pk, "producto": self.paquete.pk, "cantidad": "1"}).status_code,
            403,
        )


class CuentasEntregadasTests(TestCase):
    """Con la cuenta recibida en Entregas el despacho ya no se cambia: no se ofrece «Editar despacho»."""

    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)
        item = servicios.agregar_item(cls.carlos, timezone.localdate(), crear_producto(cls.gestion), Decimal("10"), cls.gestion)
        cls.despacho = item.despacho
        servicios.despachar(cls.despacho, cls.gestion)

    def setUp(self):
        self.client.force_login(self.gestion)

    def recibir(self):
        from operacion import entregas

        entregas.recibir_cuentas([self.despacho.cuenta], "ACUMULAR", 20000, "EFECTIVO", self.gestion)

    def test_sin_recibir_se_puede_editar(self):
        pagina = self.client.get(reverse("en_reparto"))
        self.assertContains(pagina, "Editar despacho")
        self.assertNotContains(pagina, "Cuentas entregadas")

    def test_recibida_no_muestra_editar(self):
        self.recibir()
        editar = reverse("despacho_editar", args=[self.despacho.pk])
        pagina = self.client.get(reverse("en_reparto"))
        self.assertContains(pagina, "Cuentas entregadas")
        self.assertContains(pagina, "Ver detalle")
        self.assertNotContains(pagina, editar)
        detalle = self.client.get(reverse("despacho_ver", args=[self.despacho.pk]), HTTP_HX_REQUEST="true")
        self.assertContains(detalle, "Cuentas entregadas")
        self.assertNotContains(detalle, editar)
        despachos = self.client.get(reverse("despachos"), {"empleado": self.carlos.pk})
        self.assertContains(despachos, "ya no se cambia")
        self.assertNotContains(despachos, editar)


class KpisEnRepartoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        producto = crear_producto(cls.gestion)
        cls.despachos = {}
        for nombre in ("Ana", "Beto", "Zoe"):
            empleado = crear_empleado(cls.gestion, nombre=nombre)
            item = servicios.agregar_item(empleado, timezone.localdate(), producto, Decimal("10"), cls.gestion)
            servicios.despachar(item.despacho, cls.gestion)
            cls.despachos[nombre] = item.despacho

    def setUp(self):
        self.client.force_login(self.gestion)

    def recibir(self, nombre):
        from operacion import entregas

        return entregas.recibir_cuentas([self.despachos[nombre].cuenta], "ACUMULAR", 20000, "EFECTIVO", self.gestion)

    def ver(self, **datos):
        contexto = self.client.get(reverse("en_reparto"), datos).context
        orden = [d.empleado.primer_nombre for d in contexto["despachos"]]
        return orden, contexto["n_entregadas"], contexto["n_por_recibir"]

    def test_sin_recibir_todas_estan_por_recibir(self):
        self.assertEqual(self.ver(), (["Ana", "Beto", "Zoe"], 0, 3))

    def test_las_entregadas_salen_primero_y_se_cuentan(self):
        self.recibir("Zoe")
        self.assertEqual(self.ver(), (["Zoe", "Ana", "Beto"], 1, 2))
        self.assertContains(self.client.get(reverse("en_reparto")), "POR RECIBIR CUENTAS")

    def test_una_reabierta_vuelve_a_estar_por_recibir(self):
        from operacion import entregas

        self.recibir("Zoe")
        cuenta = self.despachos["Zoe"].cuenta
        cuenta.refresh_from_db()
        entregas.reabrir_entrega(cuenta.recepcion, "Corregir", crear_usuario(R.SUPER_ADMIN))
        self.assertEqual(self.ver(), (["Ana", "Beto", "Zoe"], 0, 3))

    def test_respeta_el_filtro_de_empleado(self):
        self.recibir("Zoe")
        self.assertEqual(self.ver(empleado=self.despachos["Zoe"].empleado_id), (["Zoe"], 1, 0))
        self.assertEqual(self.ver(empleado=self.despachos["Ana"].empleado_id), (["Ana"], 0, 1))


class EnRepartoParaInfoTests(TestCase):
    def test_info_ve_en_reparto_sin_el_detalle(self):
        gestion = crear_usuario(R.GESTION)
        info = crear_usuario(R.INFO)
        carlos = crear_empleado(gestion)
        item = servicios.agregar_item(carlos, timezone.localdate(), crear_producto(gestion), Decimal("50"), gestion)
        servicios.despachar(item.despacho, gestion)
        self.client.force_login(info)
        pagina = self.client.get(reverse("en_reparto"))
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, carlos.nombre_completo)
        self.assertContains(pagina, "$100.000")  # Info sí ve los valores en pesos
        self.assertNotContains(pagina, "Ver detalle")
        self.assertNotContains(pagina, "Editar despacho")
        self.assertNotContains(pagina, reverse("despacho_ver", args=[item.despacho.pk]))
        # Y por URL directa el detalle sigue cerrado.
        self.assertEqual(self.client.get(reverse("despacho_ver", args=[item.despacho.pk])).status_code, 403)

    def test_gestion_si_ve_el_detalle(self):
        gestion = crear_usuario(R.GESTION)
        item = servicios.agregar_item(crear_empleado(gestion), timezone.localdate(), crear_producto(gestion), Decimal("1"), gestion)
        servicios.despachar(item.despacho, gestion)
        self.client.force_login(gestion)
        self.assertContains(self.client.get(reverse("en_reparto")), "Ver detalle")
