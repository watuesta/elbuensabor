from django.test import TestCase
from django.urls import reverse

from catalogo.models import Producto
from operacion.tests.utils import crear_empleado, crear_producto
from personas.models import Cliente
from usuarios.models import Usuario

from .utils import crear_usuario


class FormularioArribaTests(TestCase):
    """Productos, Empleados y Clientes: el formulario va entre los KPIs y el listado, y llega cerrado."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(Usuario.Rol.ADMIN)
        cliente = Cliente(primer_nombre="Marta", primer_apellido="Prueba")
        cliente.registrar_autor(cls.admin)
        cliente.save()
        cls.vistas = (
            ("productos", "producto_editar", crear_producto(cls.admin)),
            ("empleados", "empleado_editar", crear_empleado(cls.admin)),
            ("clientes", "cliente_editar", cliente),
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

    def test_las_demas_vistas_conservan_el_lateral(self):
        self.assertContains(self.client.get(reverse("proveedores")), "catalogo__lateral")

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
