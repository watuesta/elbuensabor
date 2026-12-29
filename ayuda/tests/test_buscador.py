from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from ayuda.buscador import buscar, sin_tildes
from ayuda.guias import GUIAS
from core.tests.utils import crear_usuario
from usuarios.models import Usuario

R = Usuario.Rol


class BuscarTests(SimpleTestCase):
    def titulos(self, consulta):
        return [r.tarea.titulo if r.tarea else r.guia.titulo for r in buscar(consulta, GUIAS.values())]

    def test_lo_que_preguntaria_una_persona(self):
        casos = {
            "entrega parcial": "Recibir una entrega parcial",
            "anular abono del repartidor": "Anular una entrega parcial",
            "cómo programo un pedido": "Programar un pedido",
            "CANCELAR PEDIDOS": "Cancelar un pedido",
            "olvidé la clave": "Si olvidaste la contraseña",
            "borrar cliente": "Eliminar un cliente",
            "fiado": "Agregar un crédito",
            "adelanto": "Dar un anticipo",
            "recibir plata": "Recibir el dinero",
            "nomina": "Registrar un pago",
            "reabrir": "Reabrir una entrega",
            "excel": "Descargarlo o imprimirlo",
            "quién me debe": "Agregar un crédito",
            "cómo veo los pedidos": "Ver los pedidos",
            "necesito cancelar un pedido": "Cancelar un pedido",
            "cambiar contraseña": "Si olvidaste la contraseña",
            "cambiar clave": "Si olvidaste la contraseña",
            "creando un producto": "Crear un producto",
            "creación de usuario": "Crear un usuario",
            "creo un cliente": "Crear un cliente",
            "edición": "Corregir un despacho que ya salió",
            "fié": "Agregar un crédito",
            "debo": "Agregar un crédito",
            "vendí": "Registrar una venta",
            "festivos": "Calendario de pedidos",
        }
        for consulta, esperado in casos.items():
            with self.subTest(consulta=consulta):
                self.assertIn(esperado, self.titulos(consulta)[:6])

    def test_las_tildes_no_importan(self):
        self.assertEqual(self.titulos("crédito"), self.titulos("CREDITO"))
        self.assertTrue(self.titulos("credito"))

    def test_no_puedo_entrar_lleva_a_entrar(self):
        self.assertEqual(self.titulos("no puedo entrar")[0], "Entrar a la app")
        self.assertNotIn("Reabrir una entrega", self.titulos("entrar"))

    def test_una_palabra_parecida_no_cuenta(self):
        self.assertFalse([t for t in self.titulos("correo") if t.startswith("Corregir")])
        self.assertNotIn("Cambiar el costo u otro dato", self.titulos("adelanto"))

    def test_si_no_estan_todas_las_palabras_sale_lo_mas_parecido(self):
        parecidos = buscar("cancelar pedido helicóptero", GUIAS.values())
        self.assertEqual(parecidos[0].tarea.titulo, "Cancelar un pedido")
        self.assertFalse(parecidos[0].completo)
        self.assertEqual(self.titulos("helicóptero"), [])

    def test_tilde_pegada_como_caracter_aparte(self):
        self.assertEqual(self.titulos("cre\u0301dito"), self.titulos("crédito"))

    def test_sin_nada_que_buscar(self):
        for consulta in ("", "   ", "de la", "?!", "a"):
            self.assertEqual(self.titulos(consulta), [], consulta)

    def test_resalta_y_escapa(self):
        resultado = next(r for r in buscar("credito", GUIAS.values()) if r.tarea and r.tarea.titulo == "Agregar un crédito")
        self.assertIn("<mark>crédito</mark>", resultado.titulo)
        for r in buscar("pedido", GUIAS.values()):
            self.assertNotIn("**", r.fragmento)

    def test_sin_tildes_conserva_las_posiciones(self):
        for texto in ("Contraseña ‹ › ñÑ", "İstanbul ß ½ 日本", "a\u0301"):
            self.assertEqual(len(sin_tildes(texto)), len(texto))


class PaginaTests(TestCase):
    def buscar(self, rol, q):
        self.client.force_login(crear_usuario(rol))
        return self.client.get(reverse("ayuda"), {"q": q})

    def test_el_resultado_lleva_a_la_tarea(self):
        self.assertContains(self.buscar(R.GESTION, "despachar"), 'href="/ayuda/despachos/#despachar"')

    def test_cada_rol_encuentra_solo_lo_suyo(self):
        casos = [
            ("reabrir una entrega", "#reabrir-una-entrega", {R.SUPER_ADMIN}),
            ("anticipo", "/ayuda/nomina/#", {R.SUPER_ADMIN, R.ADMIN}),
            ("costo", "#cambiar-el-costo-u-otro-dato", {R.SUPER_ADMIN, R.ADMIN}),
            ("programar pedido", "#programar-un-pedido", set(R)),
        ]
        for rol in R:
            for q, enlace, roles in casos:
                with self.subTest(rol=rol, q=q):
                    self.assertEqual(enlace in self.buscar_como(rol, q), rol in roles)

    def buscar_como(self, rol, q):
        usuario = Usuario.objects.filter(rol=rol).first() or crear_usuario(rol)
        self.client.force_login(usuario)
        return self.client.get(reverse("ayuda"), {"q": q}).content.decode()

    def test_un_paso_oculto_no_se_encuentra(self):
        self.assertNotIn("/ayuda/en-reparto/#", self.buscar_como(R.INFO, "ver detalle porcentaje"))

    def test_sin_resultados_lo_dice_y_escapa(self):
        pagina = self.buscar(R.INFO, "<script>x</script>")
        self.assertContains(pagina, "No encontramos «&lt;script&gt;x&lt;/script&gt;»")
        self.assertNotContains(pagina, "<script>x")

    def test_a_medio_escribir_siguen_las_guias(self):
        for q in ("c", "cómo", "de la"):
            pagina = self.client.get(reverse("ayuda"), {"q": q}) if q != "c" else self.buscar(R.INFO, q)
            self.assertContains(pagina, "Empieza aquí")
            self.assertNotContains(pagina, "No encontramos")

    def test_avisa_que_es_lo_mas_parecido(self):
        self.assertContains(self.buscar(R.INFO, "programar pedido helicóptero"), "Lo más parecido a")

    def test_sin_buscar_se_ven_todas_las_guias(self):
        pagina = self.buscar(R.INFO, "")
        self.assertContains(pagina, "Primeros pasos")
        self.assertNotContains(pagina, "No encontramos")

    def test_cada_guia_tiene_el_buscador(self):
        self.client.force_login(crear_usuario(R.INFO))
        self.assertContains(self.client.get(reverse("ayuda_guia", args=["calendario"])), 'role="search"')
