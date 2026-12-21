from django.test import TestCase
from django.urls import reverse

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
