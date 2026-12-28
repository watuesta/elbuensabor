from django.test import TestCase
from django.urls import reverse

from core.permisos import INICIO_POR_ROL, MENU, PERMISOS, menu_para, puede
from usuarios.models import Usuario

from .utils import crear_usuario

R = Usuario.Rol

# Qué vistas ve cada rol (README: «Permisos por rol», columna por rol).
VISTAS_POR_ROL = {
    R.SUPER_ADMIN: {e.vista for e in MENU},
    R.ADMIN: {e.vista for e in MENU},
    R.GESTION: {"reportes", "despachos", "en_reparto", "calendario", "entregas", "ventas", "productos", "empleados", "clientes"},
    R.INFO: {"calendario", "en_reparto"},
}


class MatrizDePermisosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuarios = {rol: crear_usuario(rol) for rol in R.values}

    def test_cada_rol_entra_solo_a_sus_vistas(self):
        for rol, usuario in self.usuarios.items():
            self.client.force_login(usuario)
            for entrada in MENU:
                with self.subTest(rol=rol, vista=entrada.vista):
                    respuesta = self.client.get(reverse(entrada.url_name))
                    esperado = 200 if entrada.vista in VISTAS_POR_ROL[rol] else 403
                    self.assertEqual(respuesta.status_code, esperado)

    def test_403_muestra_sin_permiso(self):
        self.client.force_login(self.usuarios[R.INFO])
        respuesta = self.client.get(reverse("despachos"), follow=False)
        self.assertEqual(respuesta.status_code, 403)
        self.assertContains(respuesta, "Sin permiso", status_code=403)

    def test_menu_muestra_solo_las_vistas_del_rol(self):
        for rol, usuario in self.usuarios.items():
            with self.subTest(rol=rol):
                vistas = {e.vista for _, entradas in menu_para(usuario) for e in entradas}
                self.assertEqual(vistas, VISTAS_POR_ROL[rol])

    def test_menu_en_la_pagina_no_tiene_enlaces_ajenos(self):
        self.client.force_login(self.usuarios[R.GESTION])
        html = self.client.get(reverse("despachos")).content.decode()
        self.assertIn(reverse("entregas"), html)
        self.assertNotIn(reverse("usuarios"), html)
        self.assertNotIn(reverse("resumen"), html)

    def test_anonimo_va_al_ingreso(self):
        respuesta = self.client.get(reverse("despachos"))
        self.assertRedirects(respuesta, f"{reverse('login')}?next={reverse('despachos')}")

    def test_inicio_segun_rol(self):
        for rol, vista in INICIO_POR_ROL.items():
            with self.subTest(rol=rol):
                self.client.force_login(self.usuarios[rol])
                self.assertRedirects(self.client.get(reverse("inicio")), reverse(vista))

    def test_reglas_puntuales(self):
        u = self.usuarios
        # Solo Admin y Super admin cambian el porcentaje del empleado.
        self.assertTrue(puede(u[R.ADMIN], "empleados", "cambiar_porcentaje"))
        self.assertTrue(puede(u[R.SUPER_ADMIN], "empleados", "cambiar_porcentaje"))
        self.assertFalse(puede(u[R.GESTION], "empleados", "cambiar_porcentaje"))
        # Solo Super admin crea usuarios; Admin solo ve la lista.
        self.assertTrue(puede(u[R.ADMIN], "usuarios", "ver"))
        self.assertFalse(puede(u[R.ADMIN], "usuarios", "crear"))
        # Info crea pedidos, no ve montos, no entrega ni cancela.
        self.assertTrue(puede(u[R.INFO], "calendario", "crear"))
        for accion in ("ver_montos", "entregar", "cancelar", "editar"):
            self.assertFalse(puede(u[R.INFO], "calendario", accion))
        # Gestión solo ve productos.
        self.assertTrue(puede(u[R.GESTION], "productos", "ver"))
        self.assertTrue(puede(u[R.GESTION], "productos", "crear"))
        self.assertFalse(puede(u[R.GESTION], "productos", "editar"))
        self.assertFalse(puede(u[R.INFO], "productos", "crear"))

    def test_usuario_inactivo_no_tiene_permisos(self):
        usuario = crear_usuario(R.SUPER_ADMIN, correo="inactivo@ejemplo.test", is_active=False)
        self.assertFalse(puede(usuario, "resumen"))

    def test_permiso_inexistente_falla(self):
        with self.assertRaises(KeyError):
            puede(self.usuarios[R.ADMIN], "despachos", "volar")

    def test_toda_vista_del_menu_tiene_permiso_ver(self):
        for entrada in MENU:
            self.assertIn("ver", PERMISOS[entrada.vista])
