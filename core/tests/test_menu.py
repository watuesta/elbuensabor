import re

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from finanzas.models import MovimientoCaja
from usuarios.models import Usuario

from .utils import crear_usuario

R = Usuario.Rol


class MenuPlegableTests(TestCase):
    """Operación, Gestión y Finanzas se pliegan; Inicio y Sistema quedan siempre a la vista."""

    def test_grupos_plegables(self):
        self.client.force_login(crear_usuario(R.SUPER_ADMIN))
        pagina = self.client.get(reverse("ventas"))
        for clave in ("operacion", "gestion", "finanzas"):
            self.assertContains(pagina, f'data-plegar="{clave}"')
            self.assertContains(pagina, f'id="menu-{clave}"')
        self.assertNotContains(pagina, 'data-plegar="inicio"')
        self.assertNotContains(pagina, 'data-plegar="sistema"')
        # La página actual (Ventas, en Operación) siempre abre su grupo aunque se haya plegado.
        self.assertContains(pagina, 'g !== "operacion"')

    def test_info_solo_ve_sus_grupos(self):
        self.client.force_login(crear_usuario(R.INFO))
        pagina = self.client.get(reverse("calendario"))
        self.assertContains(pagina, 'data-plegar="operacion"')
        self.assertNotContains(pagina, 'data-plegar="finanzas"')


class BarraSuperiorTests(TestCase):
    """Ruta a la izquierda y usuario a la derecha, en todas las vistas con sesión."""

    def ruta(self, respuesta):
        """Los niveles de la ruta como texto, sin la casita."""
        html = respuesta.content.decode()
        nav = re.search(r'<nav class="ruta".*?</nav>', html, re.S).group(0)
        niveles = re.findall(r"<li[^>]*>(.*?)</li>", nav, re.S)[1:]
        return [re.sub(r"<[^>]+>", "", n).strip() for n in niveles]

    def test_ruta_de_una_vista(self):
        self.client.force_login(crear_usuario(R.SUPER_ADMIN))
        self.assertEqual(self.ruta(self.client.get(reverse("ventas"))), ["Operación", "Ventas"])

    def test_inicio_no_se_repite_como_grupo(self):
        self.client.force_login(crear_usuario(R.SUPER_ADMIN))
        self.assertEqual(self.ruta(self.client.get(reverse("resumen"))), ["Resumen del negocio"])

    def test_detalle_agrega_su_nivel_y_la_seccion_es_enlace(self):
        usuario = crear_usuario(R.SUPER_ADMIN)
        self.client.force_login(usuario)
        movimiento = MovimientoCaja.objects.create(
            tipo=MovimientoCaja.Tipo.APORTE, fecha=timezone.localdate(), valor=1000, creado_por=usuario
        )
        pagina = self.client.get(reverse("movimiento_caja", args=[movimiento.pk]))
        self.assertEqual(self.ruta(pagina), ["Finanzas", "Movimientos de caja", str(movimiento)])
        self.assertContains(pagina, f'<a href="{reverse("movimientos_caja")}?mes=')

    def test_sin_permiso(self):
        self.client.force_login(crear_usuario(R.INFO))
        pagina = self.client.get(reverse("ventas"))
        self.assertEqual(pagina.status_code, 403)
        self.assertIn('<li aria-current="page">Sin permiso</li>', pagina.content.decode())

    def test_usuario_una_sola_vez_para_cada_rol(self):
        for rol, inicio in ((R.SUPER_ADMIN, "resumen"), (R.ADMIN, "resumen"), (R.GESTION, "despachos"), (R.INFO, "calendario")):
            with self.subTest(rol=rol):
                self.client.force_login(crear_usuario(rol, nombre="Persona Inventada"))
                pagina = self.client.get(reverse(inicio))
                self.assertContains(pagina, 'class="usuario__boton"', count=1)
                self.assertContains(pagina, f'action="{reverse("logout")}"', count=1)
                self.assertContains(pagina, ">PI</span>")

    def test_el_menu_de_usuario_abre_sin_javascript(self):
        self.client.force_login(crear_usuario(R.INFO))
        html = self.client.get(reverse("calendario")).content.decode()
        menu = re.search(r'<details class="usuario".*?</details>', html, re.S).group(0)
        self.assertIn("<summary", menu)
        self.assertIn(f'action="{reverse("logout")}"', menu)
        self.assertNotIn("x-cloak", menu)
