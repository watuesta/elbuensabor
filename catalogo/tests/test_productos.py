from django.test import TestCase
from django.urls import reverse

from catalogo.models import Producto
from core.tests.utils import crear_usuario
from usuarios.models import Usuario

R = Usuario.Rol


class ProductoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(R.ADMIN)
        cls.gestion = crear_usuario(R.GESTION)
        cls.info = crear_usuario(R.INFO)

    def crear(self, nombre="PAQUETE PRUEBA", tipo=Producto.Tipo.AREPAS, costo=2000):
        producto = Producto(nombre=nombre, tipo=tipo, costo_unitario=costo)
        producto.registrar_autor(self.admin)
        producto.save()
        return producto

    def test_unidad_sale_del_tipo(self):
        self.assertEqual(self.crear("A", Producto.Tipo.AREPAS).unidad, Producto.Unidad.PAQUETE)
        self.assertEqual(self.crear("B", Producto.Tipo.MASA).unidad, Producto.Unidad.KG)

    def test_admin_crea_con_costo_en_formato_colombiano(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(
            reverse("productos"), {"nombre": "  masa  de prueba kg ", "tipo": "MASA", "costo_unitario": "$3.000"}
        )
        self.assertRedirects(respuesta, reverse("productos"))
        producto = Producto.objects.get()
        self.assertEqual(producto.nombre, "MASA DE PRUEBA KG")
        self.assertEqual(producto.costo_unitario, 3000)
        self.assertEqual(producto.unidad, "KG")
        self.assertEqual(producto.creado_por, self.admin)

    def test_editar_guarda_quien_edito(self):
        producto = self.crear()
        otro_admin = crear_usuario(R.SUPER_ADMIN)
        self.client.force_login(otro_admin)
        self.client.post(
            reverse("producto_editar", args=[producto.pk]), {"nombre": producto.nombre, "tipo": "MASA", "costo_unitario": "2500"}
        )
        producto.refresh_from_db()
        self.assertEqual((producto.costo_unitario, producto.unidad), (2500, "KG"))
        self.assertEqual(producto.creado_por, self.admin)
        self.assertEqual(producto.actualizado_por, otro_admin)

    def test_costo_obligatorio_en_el_formulario(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("productos"), {"nombre": "X", "tipo": "MASA", "costo_unitario": ""})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Producto.objects.exists())

    def test_nombre_repetido_sin_importar_mayusculas(self):
        self.crear("MASA AMARILLA")
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("productos"), {"nombre": "masa amarilla", "tipo": "MASA", "costo_unitario": "1"})
        self.assertContains(respuesta, "Ya existe un producto con este nombre.")
        self.assertEqual(Producto.objects.count(), 1)

    def test_costo_escrito_se_conserva_si_el_formulario_tiene_errores(self):
        self.crear("MASA AMARILLA")
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("productos"), {"nombre": "MASA AMARILLA", "tipo": "MASA", "costo_unitario": "3.000"})
        self.assertContains(respuesta, 'value="3.000"')

    def test_tipo_enviado_no_rompe_el_javascript(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("productos"), {"nombre": "", "tipo": "');alert(1);('", "costo_unitario": ""})
        # La comilla sale escapada para JavaScript: Alpine la ve como texto, no como código.
        self.assertContains(respuesta, "tipo: '\\u0027)\\u003Balert(1)")

    def test_eliminado_libera_el_nombre(self):
        viejo = self.crear("MASA AMARILLA")
        viejo.activo = False
        viejo.save()
        self.client.force_login(self.admin)
        self.client.post(reverse("productos"), {"nombre": "MASA AMARILLA", "tipo": "MASA", "costo_unitario": "1"})
        self.assertEqual(Producto.objects.filter(activo=True).count(), 1)

    def test_eliminar_es_borrado_logico(self):
        producto = self.crear()
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("producto_eliminar", args=[producto.pk]))
        self.assertRedirects(respuesta, reverse("productos"))
        producto.refresh_from_db()
        self.assertFalse(producto.activo)
        self.assertEqual(producto.actualizado_por, self.admin)
        self.assertNotContains(self.client.get(reverse("productos")), "PAQUETE PRUEBA")

    def test_gestion_no_edita_ni_elimina(self):
        producto = self.crear()
        self.client.force_login(self.gestion)
        lista = self.client.get(reverse("productos"))
        self.assertContains(lista, "PAQUETE PRUEBA")
        self.assertNotContains(lista, reverse("producto_editar", args=[producto.pk]))
        for url, datos in [
            (reverse("producto_editar", args=[producto.pk]), {"nombre": "X", "tipo": "MASA", "costo_unitario": "1"}),
            (reverse("producto_eliminar", args=[producto.pk]), {}),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, datos).status_code, 403)
        self.assertEqual(self.client.get(reverse("producto_editar", args=[producto.pk])).status_code, 403)

    def test_info_no_crea(self):
        self.client.force_login(self.info)
        datos = {"nombre": "X", "tipo": "MASA", "costo_unitario": "1"}
        self.assertEqual(self.client.post(reverse("productos"), datos).status_code, 403)
        self.assertFalse(Producto.objects.exists())

    def test_buscar_sin_tildes_y_sin_costo_para_info(self):
        self.crear("AREPA DE MAÍZ PELADO")
        self.client.force_login(self.info)
        datos = self.client.get(reverse("buscar_productos"), {"q": "maiz"}).json()["resultados"]
        self.assertEqual([r["texto"] for r in datos], ["AREPA DE MAÍZ PELADO"])
        self.assertIsNone(datos[0]["costo"])
        self.assertNotIn("$", datos[0]["detalle"])

        self.client.force_login(self.gestion)
        datos = self.client.get(reverse("buscar_productos"), {"q": "maiz"}).json()["resultados"]
        self.assertEqual(datos[0]["costo"], 2000)

    def test_buscar_no_muestra_eliminados(self):
        producto = self.crear("AREPA VIEJA")
        producto.activo = False
        producto.save()
        self.client.force_login(self.gestion)
        self.assertEqual(self.client.get(reverse("buscar_productos"), {"q": "vieja"}).json()["resultados"], [])

    def test_filtrar_lista(self):
        self.crear("PAQUETE AREPA 300")
        self.crear("MASA BLANCA", Producto.Tipo.MASA)
        self.client.force_login(self.gestion)
        respuesta = self.client.get(reverse("productos"), {"q": "blanca"})
        self.assertContains(respuesta, "MASA BLANCA")
        self.assertEqual([p.nombre for p in respuesta.context["objetos"]], ["MASA BLANCA"])
