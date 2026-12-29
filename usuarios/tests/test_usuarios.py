from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse

from core.tests.utils import crear_usuario
from usuarios.enlaces import enlace_crear_contrasena
from usuarios.models import Usuario

R = Usuario.Rol


class UsuarioTests(TestCase):
    def test_documento_sin_puntos_correo_en_minusculas_y_firma(self):
        usuario = Usuario.objects.create_user("1.234.567", email="Will@Ejemplo.TEST", nombre="Will", rol=R.SUPER_ADMIN)
        self.assertEqual(usuario.documento, "1234567")
        self.assertEqual(usuario.email, "will@ejemplo.test")
        self.assertEqual(usuario.firma, "Will · Super admin")
        self.assertEqual(usuario.iniciales, "W")
        self.assertFalse(usuario.has_usable_password())

    def test_iniciales(self):
        casos = {"William Atuesta": "WA", "Juan Carlos Pérez": "JC", "  ana   gómez ": "AG", "Will": "W", "": "1", "   ": "1",
                 "Pedro - Domicilios": "PD", "Ana (reparto)": "A", "-": "1"}
        for nombre, iniciales in casos.items():
            with self.subTest(nombre=nombre):
                self.assertEqual(Usuario(nombre=nombre, documento="1234567").iniciales, iniciales)

    def test_correo_es_opcional(self):
        uno = Usuario.objects.create_user("11111111", nombre="Uno", rol=R.INFO)
        dos = Usuario.objects.create_user("22222222", nombre="Dos", rol=R.INFO)
        self.assertIsNone(uno.email)
        self.assertIsNone(dos.email)

    def test_documento_repetido_o_invalido_es_error_de_validacion(self):
        Usuario.objects.create_user("12345678", nombre="Ana", rol=R.GESTION)
        otro = Usuario(documento="12.345.678", nombre="Ana 2", rol=R.INFO)
        otro.set_unusable_password()
        with self.assertRaises(ValidationError) as error:
            otro.full_clean()
        self.assertIn("Ya existe un usuario con este número de documento.", str(error.exception))
        raro = Usuario(documento="12AB", nombre="Raro", rol=R.INFO)
        raro.set_unusable_password()
        with self.assertRaises(ValidationError):
            raro.full_clean()

    def test_correo_repetido_con_otras_mayusculas_es_error_de_validacion(self):
        Usuario.objects.create_user("12345678", email="ana@ejemplo.test", nombre="Ana", rol=R.GESTION)
        otro = Usuario(documento="87654321", email="Ana@Ejemplo.test", nombre="Ana 2", rol=R.INFO)
        otro.set_unusable_password()
        with self.assertRaises(ValidationError) as error:
            otro.full_clean()
        self.assertIn("Ya existe un usuario con este correo.", str(error.exception))

    def test_rol_obligatorio(self):
        with self.assertRaises(ValueError):
            Usuario.objects.create_user("12345678", nombre="Sin rol")

    def test_superusuario_queda_como_super_admin(self):
        usuario = Usuario.objects.create_superuser("99999999", "clave-de-prueba-123", nombre="Dueño")
        self.assertEqual(usuario.rol, R.SUPER_ADMIN)


class IngresoTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario(R.GESTION, documento="1023456789")

    def ingresar(self, documento, clave="clave-de-prueba-123"):
        return self.client.post(reverse("login"), {"username": documento, "password": clave})

    def test_ingresa_con_documento_aunque_tenga_puntos(self):
        respuesta = self.ingresar("1.023.456.789")
        self.assertRedirects(respuesta, reverse("inicio"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.usuario.pk)

    def test_con_correo_ya_no_entra(self):
        self.ingresar(self.usuario.email)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_clave_equivocada(self):
        respuesta = self.ingresar("1023456789", "otra")
        self.assertContains(respuesta, "no coinciden")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_usuario_desactivado_no_entra(self):
        self.usuario.is_active = False
        self.usuario.save()
        self.ingresar("1023456789")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_pagina_de_ingreso_pide_documento(self):
        self.assertContains(self.client.get(reverse("login")), "Número de documento")

    def test_cerrar_sesion(self):
        self.client.force_login(self.usuario)
        respuesta = self.client.post(reverse("logout"))
        self.assertRedirects(respuesta, reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class EnlaceCrearContrasenaTests(TestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user("55555555", nombre="Nuevo", rol=R.INFO)
        self.enlace = enlace_crear_contrasena(RequestFactory().get("/"), self.usuario)

    def test_no_acepta_una_clave_parecida_al_nombre_al_documento_o_al_correo(self):
        usuario = Usuario.objects.create_user("1023456789", nombre="Fulanito Pruebas", email="buzon.ficticio@ejemplo.test", rol=R.INFO)
        ruta = enlace_crear_contrasena(RequestFactory().get("/"), usuario).removeprefix("http://testserver")
        formulario = self.client.get(ruta).url
        for clave, campo in (("FulanitoPruebas", "nombre"), ("a1023456789", "número de documento"), ("buzon.ficticio", "correo")):
            with self.subTest(campo=campo):
                respuesta = self.client.post(formulario, {"new_password1": clave, "new_password2": clave})
                self.assertContains(respuesta, f"muy parecida a {campo}")
        usuario.refresh_from_db()
        self.assertFalse(usuario.has_usable_password())
        otra = "cafe-con-panela-77"
        self.client.post(formulario, {"new_password1": otra, "new_password2": otra})
        usuario.refresh_from_db()
        self.assertTrue(usuario.check_password(otra))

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


class HallazgosDocumentoTests(TestCase):
    def test_documento_largo_con_puntos_se_acepta(self):
        from usuarios.forms import IngresoForm
        from usuarios.forms_gestion import UsuarioForm

        self.assertEqual(IngresoForm().fields["username"].widget.attrs["maxlength"], "25")
        form = UsuarioForm({"nombre": "Largo", "documento": "1.234.567.890.123", "rol": R.INFO, "is_active": "on"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["documento"], "1234567890123")

    def test_documento_provisional(self):
        usuario = Usuario.objects.create_user("12345678", nombre="Real", rol=R.INFO)
        self.assertFalse(usuario.documento_provisional)
        usuario.documento = f"{usuario.pk:05d}"
        usuario.save()
        self.assertTrue(usuario.documento_provisional)
        super_admin = crear_usuario(R.SUPER_ADMIN)
        self.client.force_login(super_admin)
        self.assertContains(self.client.get(reverse("usuarios")), "documento provisional")
