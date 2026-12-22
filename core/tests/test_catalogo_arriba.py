from django.test import TestCase
from django.urls import reverse

from catalogo.models import Producto
from operacion.tests.utils import crear_empleado, crear_producto
from personas.models import Cliente
from usuarios.models import Usuario

from .utils import crear_usuario


class FormularioArribaTests(TestCase):
    """Productos, Empleados, Clientes y Usuarios: el formulario va entre los KPIs y el listado, y llega cerrado."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(Usuario.Rol.SUPER_ADMIN)  # el único que gestiona Usuarios
        cliente = Cliente(primer_nombre="Marta", primer_apellido="Prueba")
        cliente.registrar_autor(cls.admin)
        cliente.save()
        cls.vistas = (
            ("productos", "producto_editar", crear_producto(cls.admin)),
            ("empleados", "empleado_editar", crear_empleado(cls.admin)),
            ("clientes", "cliente_editar", cliente),
            ("usuarios", "usuario_editar", crear_usuario(Usuario.Rol.INFO)),
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def test_orden_y_cerrado_al_entrar(self):
        for lista, _, _ in self.vistas:
            with self.subTest(vista=lista):
                html = self.client.get(reverse(lista)).content.decode()
                posiciones = [html.index(t) for t in ('class="kpis"', 'id="formulario"', 'class="tarjeta lista"')]
                self.assertEqual(posiciones, sorted(posiciones))
                self.assertIn("formAbierto: false", html)
                self.assertNotIn("catalogo__lateral", html)

    def test_abierto_al_pedirlo_editar_o_con_errores(self):
        for lista, editar, objeto in self.vistas:
            casos = {
                "nuevo": self.client.get(reverse(lista), {"nuevo": "1"}),
                "editar": self.client.get(reverse(editar, args=[objeto.pk])),
                "errores": self.client.post(reverse(lista), {}),
            }
            for caso, respuesta in casos.items():
                with self.subTest(vista=lista, caso=caso):
                    self.assertContains(respuesta, "formAbierto: true")
                    # Al editar o con errores, cerrar vuelve a la lista limpia.
                    (self.assertNotContains if caso == "nuevo" else self.assertContains)(respuesta, "window.location = ")

    def test_roles_debajo_del_listado(self):
        # Admin ve la lista y la tarjeta de roles, pero no el formulario.
        for usuario, ve_formulario in ((self.admin, True), (crear_usuario(Usuario.Rol.ADMIN), False)):
            with self.subTest(rol=usuario.rol):
                self.client.force_login(usuario)
                html = self.client.get(reverse("usuarios")).content.decode()
                self.assertLess(html.index('class="tarjeta lista"'), html.index("Qué puede hacer cada rol"))
                self.assertEqual('id="formulario"' in html, ve_formulario)
                self.assertIn('name="estado"', html)  # el filtro sigue en el buscador

    def test_las_demas_vistas_conservan_el_lateral(self):
        self.assertContains(self.client.get(reverse("proveedores")), "catalogo__lateral")
        # Compras y Gastos muestran además sus barras en esa columna.
        for vista, titulo in (("compras", "Por proveedor"), ("gastos", "Por categoría")):
            with self.subTest(vista=vista):
                self.assertContains(self.client.get(reverse(vista)), titulo)

    def test_gestion_crea_productos_pero_no_los_edita(self):
        gestion = crear_usuario(Usuario.Rol.GESTION)
        self.client.force_login(gestion)
        pagina = self.client.get(reverse("productos"))
        self.assertContains(pagina, "Nuevo producto")
        self.assertNotContains(pagina, 'title="Editar"')
        self.client.post(reverse("productos"), {"nombre": "MASA NUEVA KG", "tipo": "MASA", "costo_unitario": "1.800"})
        nuevo = Producto.objects.get(nombre="MASA NUEVA KG")
        self.assertEqual((nuevo.creado_por, nuevo.costo_unitario), (gestion, 1800))
        self.assertEqual(self.client.get(reverse("producto_editar", args=[nuevo.pk])).status_code, 403)
