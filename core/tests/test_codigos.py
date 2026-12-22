from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.apps import apps
from django.db import connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from catalogo.models import Producto
from core.busqueda import filtrar_por_texto
from core.codigos import PREFIJOS, ConCodigo, codigo_de, buscar_codigo
from finanzas.models import Gasto, PagoNomina
from operacion.tests.utils import crear_empleado, crear_producto
from usuarios.models import Usuario

from .utils import crear_usuario


class ConvencionTests(SimpleTestCase):
    def test_empieza_en_1001(self):
        self.assertEqual(codigo_de("Gasto", 1), "GA-1001")
        self.assertEqual(codigo_de(Producto, 42), "PR-1042")
        self.assertEqual(Producto().codigo, "")  # sin guardar todavía

    def test_cada_modelo_tiene_su_prefijo_sin_repetir(self):
        self.assertEqual(len(set(PREFIJOS.values())), len(PREFIJOS))
        con_codigo = {m.__name__ for m in apps.get_models() if issubclass(m, ConCodigo)}
        self.assertEqual(con_codigo, set(PREFIJOS))

    def test_se_escribe_de_varias_formas(self):
        for texto in ("GA-1042", "ga1042", "ga 1042", " Ga - 1042 "):
            with self.subTest(texto=texto):
                self.assertEqual(buscar_codigo(Gasto, texto)[0], 42)
        for texto in ("1042", "PR-1042", "mega 1042", "recibo ga 1042", "GA-10", "", None):
            with self.subTest(texto=texto):
                self.assertIsNone(buscar_codigo(Gasto, texto)[0])


class BuscarPorCodigoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(Usuario.Rol.ADMIN)

    def test_lista_y_buscador(self):
        uno, otro = crear_producto(self.admin, "UNO"), crear_producto(self.admin, "OTRO")
        self.client.force_login(self.admin)
        pagina = self.client.get(reverse("productos"), {"q": uno.codigo.lower()})
        self.assertEqual(list(pagina.context["objetos"]), [uno])
        self.assertContains(pagina, uno.codigo)
        datos = self.client.get(reverse("buscar_productos"), {"q": otro.codigo}).json()["resultados"]
        self.assertEqual([r["id"] for r in datos], [otro.pk])
        self.assertFalse(filtrar_por_texto(Producto.objects.all(), f"{uno.codigo} otro", ["nombre"]).exists())

    def test_finanzas_encuentra_el_codigo_de_otro_mes(self):
        viejo = Gasto(fecha=timezone.localdate().replace(year=2024), categoria="OTRO", detalle="Viejo", valor=5000, medio_pago="EFECTIVO")
        viejo.registrar_autor(self.admin)
        viejo.save()
        self.client.force_login(self.admin)
        pagina = self.client.get(reverse("gastos"), {"q": viejo.codigo})
        self.assertEqual(list(pagina.context["objetos"]), [viejo])
        self.assertContains(pagina, " 2024")  # se ve que es de otro año
        # Ya está pagado: no sale en «por pagar» ni con su código.
        self.assertEqual(list(self.client.get(reverse("gastos"), {"q": viejo.codigo, "estado": "por_pagar"}).context["objetos"]), [])
        self.assertEqual(list(self.client.get(reverse("gastos"), {"q": "Viejo"}).context["objetos"]), [])


    def test_no_es_palabra_y_prefijo(self):
        luis = crear_empleado(self.admin, "Luis")
        pago = PagoNomina(empleado=luis, concepto="SALARIO", fecha=timezone.localdate(), valor=9000, medio_pago="EFECTIVO", nota="recibo no 4512")
        pago.registrar_autor(self.admin)
        pago.save()
        self.client.force_login(self.admin)
        for texto in ("recibo no 4512", "no 4512", pago.codigo, pago.codigo.replace("-", " ")):
            with self.subTest(texto=texto):
                self.assertEqual(list(self.client.get(reverse("nomina"), {"q": texto}).context["objetos"]), [pago])


class GuardadosSimultaneosTests(TransactionTestCase):
    def test_varios_usuarios_al_tiempo_no_repiten_codigo(self):
        personas = 8
        usuarios = [crear_usuario(Usuario.Rol.ADMIN, documento=f"90000{n}", email=f"persona{n}@ejemplo.test") for n in range(personas)]
        salida = Barrier(personas)  # todos guardan en el mismo instante

        def registrar(usuario):
            try:
                salida.wait(timeout=10)
                return [crear_producto(usuario, f"PRODUCTO {usuario.pk} {n}").codigo for n in range(5)]
            finally:
                connection.close()

        with ThreadPoolExecutor(personas) as hilos:
            codigos = [codigo for lote in hilos.map(registrar, usuarios) for codigo in lote]
        self.assertEqual(len(codigos), 40)
        self.assertEqual(len(set(codigos)), 40)
