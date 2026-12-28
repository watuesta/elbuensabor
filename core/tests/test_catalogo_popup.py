from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Producto
from finanzas import servicios
from finanzas.models import Compra, Gasto, PagoNomina, Proveedor
from operacion.tests.utils import crear_empleado, crear_producto
from personas.models import Cliente, Empleado
from usuarios.models import Usuario

from .utils import crear_usuario

HTMX = {"HTTP_HX_REQUEST": "true"}


def guardar(objeto, autor):
    objeto.registrar_autor(autor)
    objeto.save()
    return objeto


class PopupsDeCatalogoTests(TestCase):
    """Crear y editar abren un popup en Productos, Empleados, Clientes, Usuarios y Finanzas."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(Usuario.Rol.SUPER_ADMIN)
        cls.hoy = timezone.localdate()
        cls.luis = crear_empleado(cls.admin, "Luis")
        Empleado.objects.filter(pk=cls.luis.pk).update(tipo=Empleado.Tipo.PRODUCCION)
        cls.luis.refresh_from_db()
        cls.proveedor = guardar(Proveedor(nombre="Molinos de Prueba"), cls.admin)
        factura = {"fecha": cls.hoy, "detalle": "Prueba", "valor": 5000, "medio_pago": "EFECTIVO"}
        # vista -> (URL de editar, registro, datos válidos para crear otro)
        cls.vistas = {
            "productos": ("producto_editar", crear_producto(cls.admin), {"nombre": "MASA NUEVA", "tipo": "MASA", "costo_unitario": "1.800"}),
            "empleados": ("empleado_editar", cls.luis, {
                "tipo": "REPARTIDOR", "primer_nombre": "Rosa", "primer_apellido": "Prueba", "celular": "300", "porcentaje_ganancia": "20"}),
            "clientes": ("cliente_editar", guardar(Cliente(primer_nombre="Marta", primer_apellido="Prueba"), cls.admin), {
                "primer_nombre": "Pepe", "primer_apellido": "Prueba"}),
            "usuarios": ("usuario_editar", crear_usuario(Usuario.Rol.INFO), {
                "nombre": "Nueva Persona", "documento": "1098765432", "rol": "INFO", "is_active": "on"}),
            "proveedores": ("proveedor_editar", cls.proveedor, {"nombre": "Empaques de Prueba"}),
            "compras": ("compra_editar", guardar(Compra(proveedor=cls.proveedor, **factura), cls.admin), {
                "fecha": cls.hoy.isoformat(), "proveedor": cls.proveedor.pk, "detalle": "Maíz", "valor": "20.000", "pagada": "on", "medio_pago": "EFECTIVO"}),
            "gastos": ("gasto_editar", guardar(Gasto(categoria="OTRO", **factura), cls.admin), {
                "fecha": cls.hoy.isoformat(), "categoria": "OTRO", "detalle": "Aseo", "valor": "7.000", "pagada": "on", "medio_pago": "EFECTIVO"}),
            "nomina": ("pago_editar", guardar(PagoNomina(
                empleado=cls.luis, concepto="SALARIO", fecha=cls.hoy, valor=9000, medio_pago="EFECTIVO"), cls.admin), {
                "empleado": cls.luis.pk, "concepto": "SALARIO", "fecha": cls.hoy.isoformat(), "valor": "90.000", "medio_pago": "EFECTIVO"}),
        }

    def setUp(self):
        self.client.force_login(self.admin)

    def test_la_lista_llega_sin_formulario(self):
        for vista, (editar, objeto, _) in self.vistas.items():
            with self.subTest(vista=vista):
                pagina = self.client.get(reverse(vista))
                self.assertNotContains(pagina, "Los campos con * son obligatorios")
                self.assertContains(pagina, f'hx-get="{reverse(vista)}?nuevo=1"')
                self.assertContains(pagina, f'hx-get="{reverse(editar, args=[objeto.pk])}"')

    def test_todo_buscador_autocompleta(self):
        # Regla del proyecto: ningún catálogo se queda sin sugerencias.
        for vista in self.vistas:
            with self.subTest(vista=vista):
                url = self.client.get(reverse(vista)).context["url_busqueda"]
                self.assertTrue(url)
                resultados = self.client.get(url).json()["resultados"]
                self.assertTrue(resultados and all(r["texto"] for r in resultados))

    def test_todo_buscador_se_puede_borrar(self):
        for vista, (editar, objeto, _) in self.vistas.items():
            with self.subTest(vista=vista):
                self.assertContains(self.client.get(reverse(vista)), 'class="combobox__limpiar"')
        popup = self.client.get(reverse("nomina") + "?nuevo=1", **HTMX)
        self.assertContains(popup, 'class="combobox__limpiar"')

    def test_borrar_el_buscador_muestra_todo(self):
        # La x envía el filtro vacío: la lista vuelve completa.
        for vista in self.vistas:
            with self.subTest(vista=vista):
                pagina = self.client.get(reverse(vista), {"q": ""})
                self.assertEqual(pagina.status_code, 200)
                self.assertNotContains(pagina, "Resultados para")

    def test_crear_y_editar_abren_el_popup(self):
        for vista, (editar, objeto, _) in self.vistas.items():
            for url, titulo in ((reverse(vista) + "?nuevo=1", "Nuev"), (reverse(editar, args=[objeto.pk]), "Editar ")):
                with self.subTest(url=url):
                    popup = self.client.get(url, **HTMX)
                    self.assertTemplateUsed(popup, "componentes/modal.html")
                    self.assertContains(popup, titulo)
                    self.assertNotContains(popup, "<html")
                    self.assertIn("no-store", popup["Cache-Control"])
                    self.assertContains(popup, " autofocus", count=1)
                    # Sin JavaScript, la misma ficha es una página.
                    pagina = self.client.get(url)
                    self.assertTemplateUsed(pagina, "componentes/modal_pagina.html")
                    self.assertIn("HX-Request", pagina["Vary"])
                    self.assertContains(pagina, "Los campos con * son obligatorios")

    def test_con_errores_sigue_abierto(self):
        for vista in self.vistas:
            with self.subTest(vista=vista):
                # Falta algún campo obligatorio; lo escrito en los demás se conserva.
                escrito = "telefono" if vista == "proveedores" else "nombre" if vista in ("productos", "usuarios") else "nota"
                popup = self.client.post(reverse(vista), {escrito: "ESCRITO", "primer_nombre": "ESCRITO"}, **HTMX)
                self.assertTemplateUsed(popup, "componentes/modal.html")
                self.assertContains(popup, "campo__error")
                self.assertContains(popup, 'value="ESCRITO"')
                self.assertContains(popup, 'x-init="cambios = true;')  # Esc no cierra: se perdería lo escrito
                self.assertNotIn("HX-Redirect", popup)

    def test_guardar_cierra_y_vuelve_a_la_lista(self):
        for vista, (_, objeto, datos) in self.vistas.items():
            with self.subTest(vista=vista):
                antes = type(objeto).objects.count()
                respuesta = self.client.post(reverse(vista), datos, **HTMX)
                self.assertTrue(respuesta["HX-Redirect"].startswith(reverse(vista)))
                self.assertEqual(type(objeto).objects.count(), antes + 1)

    def test_permisos_por_rol(self):
        self.client.force_login(self.vistas["usuarios"][1])  # rol Info
        for vista, (editar, objeto, datos) in self.vistas.items():
            with self.subTest(vista=vista):
                self.assertEqual(self.client.get(reverse(vista) + "?nuevo=1").status_code, 403)
                self.assertEqual(self.client.get(reverse(editar, args=[objeto.pk])).status_code, 403)
                self.assertEqual(self.client.post(reverse(vista), datos).status_code, 403)

    def test_gestion_crea_productos_pero_no_los_edita(self):
        gestion = crear_usuario(Usuario.Rol.GESTION)
        self.client.force_login(gestion)
        editar, objeto, datos = self.vistas["productos"]
        self.assertNotContains(self.client.get(reverse("productos")), 'title="Editar"')
        self.client.post(reverse("productos"), datos, **HTMX)
        self.assertEqual(Producto.objects.get(nombre="MASA NUEVA").creado_por, gestion)
        self.assertEqual(self.client.get(reverse(editar, args=[objeto.pk]), **HTMX).status_code, 403)

    def test_admin_ve_usuarios_pero_no_los_crea(self):
        self.client.force_login(crear_usuario(Usuario.Rol.ADMIN))
        pagina = self.client.get(reverse("usuarios"))
        self.assertContains(pagina, "Qué puede hacer cada rol")
        self.assertNotContains(pagina, "?nuevo=1")
        self.assertEqual(self.client.get(reverse("usuarios") + "?nuevo=1").status_code, 403)

    def test_abrir_un_popup_no_consume_el_enlace_de_contrasena(self):
        self.client.post(reverse("usuarios"), self.vistas["usuarios"][2], **HTMX)
        self.client.get(reverse("usuarios") + "?nuevo=1", **HTMX)
        self.assertContains(self.client.get(reverse("usuarios")), "Enlace para Nueva Persona")

    def test_nomina_lleva_el_anticipo_pendiente(self):
        servicios.guardar_pago(
            PagoNomina(empleado=self.luis, concepto="ANTICIPO", fecha=self.hoy, valor=20000, medio_pago="EFECTIVO"), self.admin
        )
        self.assertEqual(self.client.get(reverse("nomina") + "?nuevo=1", **HTMX).context["saldos_anticipo"], {self.luis.pk: 20000})
        self.assertContains(self.client.get(reverse("nomina")), "Anticipos por descontar")

    def test_finanzas_conserva_sus_barras(self):
        for vista, titulo in (("compras", "Por proveedor"), ("gastos", "Por categoría"), ("nomina", "Por empleado")):
            with self.subTest(vista=vista):
                self.assertContains(self.client.get(reverse(vista)), titulo)
        self.assertContains(self.client.get(reverse("compras") + "?nuevo=1", **HTMX), reverse("proveedor_rapido"))

    def test_ficha_como_pagina_vuelve_al_mes_del_registro(self):
        viejo = guardar(Gasto(categoria="OTRO", fecha=self.hoy.replace(day=1) - timedelta(days=1), detalle="Viejo", valor=1, medio_pago="EFECTIVO"), self.admin)
        pagina = self.client.get(reverse("gasto_editar", args=[viejo.pk]))
        self.assertEqual(pagina.context["volver"], f"{reverse('gastos')}?mes={viejo.fecha:%Y-%m}")
