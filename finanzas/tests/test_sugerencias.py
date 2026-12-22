from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.tests.utils import crear_usuario
from finanzas.models import Compra, Gasto, PagoNomina, Proveedor
from operacion.tests.utils import crear_empleado
from personas.models import Empleado
from usuarios.models import Usuario


class SugerenciasTests(TestCase):
    """Autocompletar de Compras, Nómina y Gastos: solo lo que hay en la lista en pantalla."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(Usuario.Rol.ADMIN)
        cls.hoy = timezone.localdate()
        cls.antes = cls.hoy.replace(day=1) - timedelta(days=1)
        cls.molinos = cls.guardar(Proveedor(nombre="Molinos del Maíz"))
        cls.empaques = cls.guardar(Proveedor(nombre="Empaques"))
        cls.luis = crear_empleado(cls.admin, "Luis")
        Empleado.objects.filter(pk=cls.luis.pk).update(tipo=Empleado.Tipo.PRODUCCION, apodo="Memín")

    @classmethod
    def guardar(cls, objeto):
        objeto.registrar_autor(cls.admin)
        objeto.save()
        return objeto

    def setUp(self):
        self.client.force_login(self.admin)

    def compra(self, proveedor=None, detalle="Harina", **campos):
        datos = {"fecha": self.hoy, "valor": 5000, "medio_pago": "EFECTIVO", **campos}
        return self.guardar(Compra(proveedor=proveedor or self.molinos, detalle=detalle, **datos))

    def gasto(self, detalle, **campos):
        datos = {"fecha": self.hoy, "categoria": "OTRO", "valor": 5000, "medio_pago": "EFECTIVO", **campos}
        return self.guardar(Gasto(detalle=detalle, **datos))

    def sugeridos(self, vista, q="", **consulta):
        """Lo que sugiere el buscador tal como lo pide la página; revisa que cada sugerencia encuentre algo."""
        url = self.client.get(reverse(vista), consulta).context["url_busqueda"]
        resultados = self.client.get(url, {**self.parametros(url), "q": q}).json()["resultados"]
        for resultado in resultados:
            lista = self.client.get(reverse(vista), {**consulta, "q": resultado["texto"]})
            self.assertTrue(lista.context["objetos"], resultado)
        return [r["texto"] for r in resultados]

    @staticmethod
    def parametros(url):
        return dict(par.split("=") for par in url.split("?")[1].split("&"))

    def test_compras_sugiere_proveedor_y_detalle_sin_repetir(self):
        self.compra()
        self.compra()
        self.compra(self.empaques, "Bolsas de maíz")
        self.assertEqual(self.sugeridos("compras"), ["Empaques", "Molinos del Maíz", "Bolsas de maíz", "Harina"])
        self.assertEqual(self.sugeridos("compras", "MAIZ"), ["Molinos del Maíz", "Bolsas de maíz"])  # sin tildes

    def test_gastos_sugiere_detalle_con_su_categoria(self):
        self.gasto("Energía", categoria="SERVICIOS")
        self.gasto("Energía")
        self.gasto("Aseo")
        self.assertEqual(self.sugeridos("gastos", "energia"), ["Energía"])

    def test_nomina_sugiere_empleados_por_nombre_o_apodo(self):
        for concepto in ("SALARIO", "OTRO"):
            self.guardar(PagoNomina(empleado=self.luis, concepto=concepto, fecha=self.hoy, valor=9000, medio_pago="EFECTIVO"))
        for texto in ("", "lui", "memin"):
            with self.subTest(texto=texto):
                self.assertEqual(self.sugeridos("nomina", texto), ["Luis Prueba"])
        self.assertEqual(self.sugeridos("nomina", "pedro"), [])

    def test_solo_lo_que_hay_en_pantalla(self):
        self.gasto("Este mes")
        self.gasto("Mes pasado", fecha=self.antes)
        self.gasto("Pendiente", fecha=self.antes, pagada=False, medio_pago="")
        eliminado = self.gasto("Eliminado")
        eliminado.activo = False
        eliminado.save()
        self.assertEqual(self.sugeridos("gastos"), ["Este mes"])
        self.assertEqual(self.sugeridos("gastos", mes=f"{self.antes:%Y-%m}"), ["Mes pasado", "Pendiente"])
        self.assertEqual(self.sugeridos("gastos", estado="por_pagar"), ["Pendiente"])

    def test_por_codigo_aunque_sea_de_otro_mes(self):
        viejo = self.compra(detalle="Vieja", fecha=self.antes)
        self.compra()
        self.assertEqual(self.sugeridos("compras", viejo.codigo), [viejo.codigo])
        # Sin guion, tampoco sugiere su proveedor ni su detalle: en este mes no encontrarían nada.
        self.assertEqual(self.sugeridos("compras", viejo.codigo.replace("-", " ")), [viejo.codigo])
        self.assertEqual(self.sugeridos("compras", viejo.codigo, estado="por_pagar"), [])  # ya está pagada
        self.assertEqual(self.sugeridos("compras", "CO-99999"), [])

    def test_lo_que_encuentra_la_lista_siempre_se_sugiere(self):
        compra = self.compra(nota="factura 88")
        for texto in ("factura 88", "molinos harina"):  # por la nota; por dos campos a la vez
            with self.subTest(texto=texto):
                self.assertEqual(self.sugeridos("compras", texto), [compra.codigo])
        self.assertEqual(self.sugeridos("compras", "no existe"), [])

    def test_maximo_diez(self):
        for n in range(12):
            self.gasto(f"Gasto {n}")
        self.assertEqual(len(self.sugeridos("gastos")), 10)

    def test_solo_admin_y_super_admin(self):
        for rol in (Usuario.Rol.GESTION, Usuario.Rol.INFO):
            self.client.force_login(crear_usuario(rol))
            for vista in ("compras", "nomina", "gastos"):
                with self.subTest(rol=rol, vista=vista):
                    self.assertEqual(self.client.get(reverse(vista), {"sugerencias": "1"}).status_code, 403)
