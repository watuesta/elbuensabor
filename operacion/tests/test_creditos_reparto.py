"""Créditos desde En reparto: antes de la entrega, por cualquier rol, y cobrados por el negocio."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.urls import reverse

from core.tests.utils import crear_usuario
from operacion import entregas, servicios
from operacion.models import Credito, CuentaDia, Recepcion
from usuarios.models import Usuario

from .test_entregas import BaseEntregas

R = Usuario.Rol


class CreditosEnRepartoTests(BaseEntregas):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.info = crear_usuario(R.INFO)

    def setUp(self):
        self.cuenta, _ = self.despachar(self.carlos, [(self.paquete, 10)])  # $20.000 despachado
        self.reparto = f"{reverse('en_reparto')}?fecha={self.hoy.isoformat()}"

    def datos(self, **extra):
        return {"cliente": self.cliente.pk, "modo": "MONTO", "valor": "8.000", "detalle": "4 paquetes", "volver": self.reparto, **extra}

    def test_info_registra_el_credito_pero_no_lo_cobra_ni_lo_quita(self):
        self.client.force_login(self.info)
        pagina = self.client.get(self.reparto)
        url = reverse("reparto_credito_nuevo", args=[self.cuenta.pk])
        self.assertContains(pagina, url)
        popup = self.client.get(url)
        self.assertContains(popup, "Crear cliente")
        self.assertNotContains(popup, "El negocio ya lo cobró")
        # Aunque envíe «cobrado», Info no puede marcarlo cobrado.
        respuesta = self.client.post(url, self.datos(cobrado="on", medio_pago="EFECTIVO"))
        self.assertRedirects(respuesta, self.reparto, fetch_redirect_response=False)
        credito = Credito.objects.get()
        self.assertEqual((credito.valor, credito.vendedor, credito.fecha, credito.pagado), (8000, self.carlos, self.hoy, False))
        self.assertEqual(credito.creado_por, self.info)
        pagina = self.client.get(self.reparto)
        self.assertContains(pagina, "CRÉDITOS (1)")
        self.assertNotContains(pagina, "Marcar cobrado")
        for nombre, metodo in (("reparto_credito_editar", "get"), ("reparto_credito_quitar", "post"), ("credito_cobrar", "get")):
            self.assertEqual(getattr(self.client, metodo)(reverse(nombre, args=[credito.pk])).status_code, 403)
        # En Entregas Info no registra créditos (allí también se guardan las devoluciones).
        self.assertEqual(self.client.post(reverse("credito_agregar", args=[self.cuenta.pk]), self.datos()).status_code, 403)

    def test_gestion_lo_registra_ya_cobrado(self):
        self.client.force_login(self.gestion)
        url = reverse("reparto_credito_nuevo", args=[self.cuenta.pk])
        sin_medio = self.client.post(url, self.datos(cobrado="on"), HTTP_HX_REQUEST="true")
        self.assertEqual(sin_medio.status_code, 200)
        self.assertContains(sin_medio, "Elige cómo se cobró")
        self.assertFalse(Credito.objects.exists())
        respuesta = self.client.post(url, self.datos(cobrado="on", medio_pago="TRANSFERENCIA"), HTTP_HX_REQUEST="true")
        self.assertEqual(respuesta["HX-Redirect"], self.reparto)
        credito = Credito.objects.get()
        self.assertEqual((credito.pagado, credito.medio_pago, credito.pagado_por), (True, "TRANSFERENCIA", self.gestion))
        pagina = self.client.get(self.reparto)
        self.assertContains(pagina, "Cobrado por")
        self.assertContains(pagina, "ya los cobró el negocio")
        # En Entregas queda la trazabilidad: se descuenta igual y se avisa que lo tiene el negocio.
        entregas_pagina = self.client.get(reverse("entregas"), {"pestana": "dia", "cuenta": self.cuenta.pk})
        self.assertContains(entregas_pagina, "que ya cobró el negocio")
        self.assertContains(entregas_pagina, "antes de la entrega")
        self.assertEqual(entregas.totales(self.cuenta).dinero_a_recibir(CuentaDia.ModoComision.PAGAR_HOY), 8000)

    def test_marcar_cobrado_despues_editar_y_quitar(self):
        credito = entregas.agregar_credito(self.cuenta, self.cliente, 5000, self.hoy, "", self.info)
        self.client.force_login(self.gestion)
        self.assertContains(self.client.get(self.reparto), "Marcar cobrado")
        cobrar = reverse("credito_cobrar", args=[credito.pk])
        self.assertContains(self.client.post(cobrar, {"volver": self.reparto}), "Elige cómo se cobró")
        self.client.post(cobrar, {"medio_pago": "EFECTIVO", "volver": self.reparto})
        credito.refresh_from_db()
        self.assertEqual((credito.pagado, credito.medio_pago), (True, "EFECTIVO"))
        # Cobrado no se cambia ni se quita: primero se deshace el cobro.
        self.assertContains(self.client.post(reverse("reparto_credito_editar", args=[credito.pk]), self.datos(valor="6.000")), "deshaz el cobro")
        self.assertContains(self.client.get(self.reparto), "Deshacer cobro")
        self.client.post(reverse("credito_deshacer_cobro", args=[credito.pk]), {"volver": self.reparto})
        credito.refresh_from_db()
        self.assertEqual((credito.pagado, credito.medio_pago, credito.pagado_por), (False, "", None))
        editar = reverse("reparto_credito_editar", args=[credito.pk])
        self.assertContains(self.client.get(editar), "Editar crédito")
        self.client.post(editar, self.datos(valor="6.000"))
        credito.refresh_from_db()
        self.assertEqual(credito.valor, 6000)
        self.client.post(reverse("reparto_credito_quitar", args=[credito.pk]), {"volver": self.reparto})
        self.assertFalse(Credito.objects.exists())

    def test_no_se_quita_ni_se_deshace_mal(self):
        credito = entregas.agregar_credito(self.cuenta, self.cliente, 5000, self.hoy, "", self.gestion, "EFECTIVO")
        with self.assertRaisesMessage(ValidationError, "deshaz el cobro"):
            entregas.quitar_credito(credito, self.gestion)
        entregas.recibir_cuentas([self.cuenta], CuentaDia.ModoComision.PAGAR_HOY, 11000, Recepcion.Medio.EFECTIVO, self.gestion)
        with self.assertRaisesMessage(ValidationError, "ya se recibió"):
            entregas.deshacer_cobro(credito, self.gestion)
        self.client.force_login(self.info)
        self.assertEqual(self.client.post(reverse("credito_deshacer_cobro", args=[credito.pk])).status_code, 403)

    def test_cobro_desde_entregas_solo_trae_el_popup(self):
        credito = entregas.agregar_credito(self.cuenta, self.cliente, 5000, self.hoy, "", self.gestion)
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("entregas"), {"pestana": "dia", "cuenta": self.cuenta.pk})
        self.assertContains(pagina, 'hx-select=".modal"')
        self.assertNotContains(pagina, "volver=%2Fentregas%2Fcuentas")
        self.assertContains(pagina, reverse("credito_cobrar", args=[credito.pk]))

    def test_credito_por_productos_del_despacho(self):
        """De lo despachado: algunos productos, todo lo que queda, y los límites con devoluciones."""
        cuenta, (paquetes, masa) = self.despachar(self.juan, [(self.paquete, 10), (self.masa, 4)])  # $20.000 + $7.200
        self.client.force_login(self.info)
        url = reverse("reparto_credito_nuevo", args=[cuenta.pk])
        popup = self.client.get(url)
        self.assertContains(popup, "Algunos productos")
        self.assertContains(popup, "MASA AMARILLA SIN SAL KG")
        # Algunos productos: 3 paquetes y 1,5 kg -> 6.000 + 2.700. El valor escrito se ignora.
        self.client.post(url, self.datos(modo="PRODUCTOS", valor="1", **{f"cantidad_{paquetes.pk}": "3", f"cantidad_{masa.pk}": "1,5"}))
        credito = Credito.objects.get()
        self.assertEqual(credito.valor, 8700)
        self.assertEqual(
            sorted((l.item_id, l.cantidad, l.valor) for l in credito.items.all()),
            sorted([(paquetes.pk, Decimal("3"), 6000), (masa.pk, Decimal("1.5"), 2700)]),
        )
        self.assertIn("3 und PAQUETE AREPA 300 X12 UND", credito.descripcion)
        # No se puede dejar en crédito más de lo disponible.
        demas = self.client.post(url, self.datos(modo="PRODUCTOS", **{f"cantidad_{paquetes.pk}": "8"}))
        self.assertContains(demas, "máximo 7 und")
        self.assertContains(self.client.post(url, self.datos(modo="PRODUCTOS")), "Elige al menos un producto")
        raro = self.client.post(url, self.datos(modo="x');alert(1);//"))
        self.assertNotContains(raro, "alert(1)")
        # Todo lo que queda: 7 paquetes y 2,5 kg.
        self.client.post(url, self.datos(modo="TODO"))
        todo = Credito.objects.latest("pk")
        self.assertEqual(todo.valor, 14000 + 4500)
        self.assertContains(self.client.post(url, self.datos(modo="TODO")), "No queda nada")
        # Lo que está en crédito ya se vendió: no se devuelve ni se quita del despacho.
        with self.assertRaisesMessage(ValidationError, "quedaron en crédito"):
            entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("1")}, self.gestion)
        with self.assertRaisesMessage(ValidationError, "está en un crédito"):
            servicios.editar_despacho(cuenta.despacho, self.juan, cuenta.fecha, [(masa.pk, self.masa, Decimal("4"))], "", self.gestion)
        with self.assertRaisesMessage(ValidationError, "en créditos"):
            servicios.editar_despacho(
                cuenta.despacho, self.juan, cuenta.fecha,
                [(paquetes.pk, self.paquete, Decimal("9")), (masa.pk, self.masa, Decimal("4"))], "", self.gestion,
            )

    def test_editar_credito_por_productos(self):
        cuenta, (paquetes,) = self.despachar(self.juan, [(self.paquete, 10)])
        credito = entregas.agregar_credito(cuenta, self.cliente, 0, self.hoy, "", self.info, lineas={paquetes.pk: Decimal("4")})
        self.assertEqual(credito.valor, 8000)
        # Una devolución deja menos disponible, pero lo propio del crédito sigue contando al editarlo.
        entregas.guardar_devoluciones(cuenta, {paquetes.pk: Decimal("6")}, self.gestion)
        self.client.force_login(self.gestion)
        editar = reverse("reparto_credito_editar", args=[credito.pk])
        popup = self.client.get(editar)
        self.assertContains(popup, '"disponible": "4"')
        self.assertContains(popup, '"cantidad": "4"')
        self.client.post(editar, self.datos(modo="PRODUCTOS", **{f"cantidad_{paquetes.pk}": "2"}))
        credito.refresh_from_db()
        self.assertEqual((credito.valor, credito.items.get().cantidad), (4000, Decimal("2")))
        # Cada línea deja rastro en el historial: alta y cambio, con quién lo hizo.
        historial = list(credito.items.get().history.order_by("history_date").values_list("history_type", "cantidad", "history_user"))
        self.assertEqual(historial, [("+", Decimal("4"), self.info.pk), ("~", Decimal("2"), self.gestion.pk)])
        # Pasarlo a un valor específico quita los productos.
        self.client.post(editar, self.datos(modo="MONTO", valor="3.000"))
        credito.refresh_from_db()
        self.assertEqual((credito.valor, credito.items.count()), (3000, 0))
        # En Entregas, el formulario de monto no edita un crédito por productos.
        credito2 = entregas.agregar_credito(cuenta, self.cliente, 0, self.hoy, "", self.info, lineas={paquetes.pk: Decimal("1")})
        respuesta = self.client.post(reverse("credito_editar", args=[credito2.pk]), {"cliente": self.cliente.pk, "valor": "1", "fecha": self.hoy})
        self.assertEqual(respuesta.status_code, 404)

    def test_no_supera_lo_despachado(self):
        self.client.force_login(self.info)
        respuesta = self.client.post(reverse("reparto_credito_nuevo", args=[self.cuenta.pk]), self.datos(valor="25.000"))
        self.assertContains(respuesta, "superarían lo despachado")
        self.assertFalse(Credito.objects.exists())

    def test_con_la_cuenta_recibida_ya_no_se_agrega(self):
        entregas.recibir_cuentas([self.cuenta], CuentaDia.ModoComision.PAGAR_HOY, 16000, Recepcion.Medio.EFECTIVO, self.gestion)
        self.client.force_login(self.info)
        url = reverse("reparto_credito_nuevo", args=[self.cuenta.pk])
        self.assertNotContains(self.client.get(self.reparto), url)
        self.assertContains(self.client.post(url, self.datos()), "ya se recibió")
        self.assertFalse(Credito.objects.exists())

    def test_volver_externo_no_se_sigue(self):
        self.client.force_login(self.gestion)
        url = reverse("reparto_credito_nuevo", args=[self.cuenta.pk])
        respuesta = self.client.post(url, self.datos(volver="https://otro.example/"))
        self.assertRedirects(respuesta, self.reparto, fetch_redirect_response=False)
