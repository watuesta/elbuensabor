from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse

from core.tests.utils import crear_usuario
from usuarios.enlaces import enlace_crear_contrasena
from usuarios.models import Usuario

R = Usuario.Rol


class UsuarioTests(TestCase):
    def test_correo_en_minusculas_y_firma(self):
        usuario = Usuario.objects.create_user("Will@Ejemplo.TEST", nombre="Will", rol=R.SUPER_ADMIN)
        self.assertEqual(usuario.email, "will@ejemplo.test")
        self.assertEqual(usuario.firma, "Will · Super admin")
        self.assertEqual(usuario.inicial, "W")
        self.assertFalse(usuario.has_usable_password())

    def test_correo_repetido_con_otras_mayusculas_es_error_de_validacion(self):
        Usuario.objects.create_user("ana@ejemplo.test", nombre="Ana", rol=R.GESTION)
        otro = Usuario(email="Ana@Ejemplo.test", nombre="Ana 2", rol=R.INFO)
        otro.set_unusable_password()
        with self.assertRaises(ValidationError) as error:
            otro.full_clean()
        self.assertIn("Ya existe un usuario con este correo.", str(error.exception))

    def test_rol_obligatorio(self):
        with self.assertRaises(ValueError):
            Usuario.objects.create_user("sinrol@ejemplo.test", nombre="Sin rol")

    def test_superusuario_queda_como_super_admin(self):
        usuario = Usuario.objects.create_superuser("dueno@ejemplo.test", "clave-de-prueba-123", nombre="Dueño")
        self.assertEqual(usuario.rol, R.SUPER_ADMIN)


class IngresoTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario(R.GESTION, correo="gestion@ejemplo.test")

    def ingresar(self, correo, clave="clave-de-prueba-123"):
        return self.client.post(reverse("login"), {"username": correo, "password": clave})

    def test_ingresa_con_correo_sin_importar_mayusculas(self):
        respuesta = self.ingresar("GESTION@ejemplo.test")
        self.assertRedirects(respuesta, reverse("inicio"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.usuario.pk)

    def test_clave_equivocada(self):
        respuesta = self.ingresar("gestion@ejemplo.test", "otra")
        self.assertContains(respuesta, "no coinciden")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_usuario_desactivado_no_entra(self):
        self.usuario.is_active = False
        self.usuario.save()
        self.ingresar("gestion@ejemplo.test")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_cerrar_sesion(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(reverse("logout"))
        self.assertRedirects(respuesta, reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class EnlaceCrearContrasenaTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user("nuevo@ejemplo.test", nombre="Nuevo", rol=R.INFO)
        self.enlace = enlace_crear_contrasena(RequestFactory().get("/"), self.usuario)

    def test_crea_contrasena_y_el_enlace_queda_usado(self):
        ruta = self.enlace.removeprefix("http://testserver")
        # Django redirige a una URL sin token para no dejarlo en el historial.
        formulario = self.client.get(ruta, follow=True)
        self.assertContains(formulario, "Crea tu contraseña")
        clave = "arepa-con-queso-2026"
        respuesta = self.client.post(
            formulario.redirect_chain[-1][0], {"new_password1": clave, "new_password2": clave}
        )
        self.assertRedirects(respuesta, reverse("contrasena_lista"))
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password(clave))

        self.client.cookies.clear()
        otra_vez = self.client.get(ruta, follow=True)
        self.assertContains(otra_vez, "Este enlace ya no sirve")

    def test_enlace_alterado_no_sirve(self):
        ruta = self.enlace.removeprefix("http://testserver").rstrip("/") + "x/"
        self.assertContains(self.client.get(ruta, follow=True), "Este enlace ya no sirve")
