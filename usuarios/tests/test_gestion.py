from django.test import TestCase
from django.urls import reverse

from core.tests.utils import crear_usuario
from usuarios.models import Usuario

R = Usuario.Rol


class GestionUsuariosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.super_admin = crear_usuario(R.SUPER_ADMIN)
        cls.admin = crear_usuario(R.ADMIN)

    def test_super_admin_crea_usuario_y_ve_el_enlace_una_vez(self):
        self.client.force_login(self.super_admin)
        respuesta = self.client.post(
            reverse("usuarios"), {"nombre": "Pantalla", "documento": "1.098.765.432", "email": "", "rol": R.INFO, "is_active": "on"}, follow=True
        )
        nuevo = Usuario.objects.get(documento="1098765432")
        self.assertIsNone(nuevo.email)
        self.assertEqual(nuevo.rol, R.INFO)
        self.assertFalse(nuevo.has_usable_password())
        self.assertContains(respuesta, "Enlace para Pantalla")
        self.assertContains(respuesta, "/cuenta/crear-contrasena/")
        self.assertNotContains(self.client.get(reverse("usuarios")), "Enlace para Pantalla")

    def test_generar_enlace_para_usuario_existente(self):
        self.client.force_login(self.super_admin)
        respuesta = self.client.post(reverse("usuario_enlace", args=[self.admin.pk]), follow=True)
        self.assertContains(respuesta, f"Enlace para {self.admin}")

    def test_admin_solo_ve_la_lista(self):
        self.client.force_login(self.admin)
        lista = self.client.get(reverse("usuarios"))
        self.assertEqual(lista.status_code, 200)
        self.assertNotContains(lista, "Nuevo usuario")
        self.assertContains(lista, "Qué puede hacer cada rol")
        datos = {"nombre": "X", "documento": "44444444", "rol": R.GESTION, "is_active": "on"}
        self.assertEqual(self.client.post(reverse("usuarios"), datos).status_code, 403)
        self.assertEqual(self.client.post(reverse("usuario_desactivar", args=[self.super_admin.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("usuario_enlace", args=[self.super_admin.pk])).status_code, 403)

    def test_desactivar_usuario(self):
        gestion = crear_usuario(R.GESTION)
        self.client.force_login(self.super_admin)
        self.client.post(reverse("usuario_desactivar", args=[gestion.pk]))
        gestion.refresh_from_db()
        self.assertFalse(gestion.is_active)
        self.assertNotContains(self.client.get(reverse("usuarios")), gestion.documento)
        self.assertContains(self.client.get(reverse("usuarios"), {"estado": "inactivos"}), gestion.documento)

    def test_super_admin_no_se_desactiva_ni_se_quita_el_rol(self):
        self.client.force_login(self.super_admin)
        self.client.post(reverse("usuario_desactivar", args=[self.super_admin.pk]))
        self.super_admin.refresh_from_db()
        self.assertTrue(self.super_admin.is_active)
        respuesta = self.client.post(
            reverse("usuario_editar", args=[self.super_admin.pk]),
            {"nombre": "Yo", "documento": self.super_admin.documento, "rol": R.ADMIN, "is_active": "on"},
        )
        self.assertContains(respuesta, "No puedes quitarte el rol de Super admin")
        self.super_admin.refresh_from_db()
        self.assertEqual(self.super_admin.rol, R.SUPER_ADMIN)

    def test_quitar_rol_de_super_admin_quita_el_admin_de_django(self):
        otro = Usuario.objects.create_superuser("33333333", "clave-de-prueba-123", nombre="Otro")
        self.client.force_login(self.super_admin)
        self.client.post(
            reverse("usuario_editar", args=[otro.pk]), {"nombre": "Otro", "documento": otro.documento, "rol": R.INFO, "is_active": "on"}
        )
        otro.refresh_from_db()
        self.assertEqual(otro.rol, R.INFO)
        self.assertFalse(otro.is_staff)
        self.assertFalse(otro.is_superuser)

    def test_correo_repetido(self):
        self.client.force_login(self.super_admin)
        respuesta = self.client.post(
            reverse("usuarios"), {"nombre": "Otro", "documento": "66666666", "email": self.admin.email.upper(), "rol": R.GESTION, "is_active": "on"}
        )
        self.assertContains(respuesta, "Ya existe un usuario con este correo.")


    def test_documento_repetido(self):
        self.client.force_login(self.super_admin)
        respuesta = self.client.post(
            reverse("usuarios"), {"nombre": "Otro", "documento": self.admin.documento, "rol": R.GESTION, "is_active": "on"}
        )
        self.assertContains(respuesta, "Ya existe un usuario con este número de documento.")
