from datetime import timedelta

from django.db.models import F
from django.test import TestCase
from django.urls import reverse

from core.tests.utils import crear_usuario
from usuarios import intentos
from usuarios.enlaces import enlace_crear_contrasena
from usuarios.models import IntentoFallido, Usuario

R = Usuario.Rol
CLAVE = "clave-de-prueba-123"
DOC = "1023456789"
AVISO = "Demasiados intentos"


def pasan(minutos):
    """Envejece lo registrado, como si hubiera pasado ese tiempo."""
    IntentoFallido.objects.update(creado_en=F("creado_en") - timedelta(minutes=minutos))


class LimiteDeIntentosTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario(R.GESTION, documento=DOC)

    def ingresar(self, documento=DOC, clave=CLAVE):
        return self.client.post(reverse("login"), {"username": documento, "password": clave})

    def fallar(self, veces, documento=DOC):
        for _ in range(veces):
            respuesta = self.ingresar(documento, "equivocada")
        return respuesta

    def entro(self):
        return "_auth_user_id" in self.client.session

    def test_el_quinto_fallo_bloquea(self):
        self.assertNotContains(self.fallar(4), AVISO)
        self.assertContains(self.fallar(1), "Espera 15 minutos")
        self.assertContains(self.ingresar(), AVISO)
        self.assertFalse(self.entro())

    def test_los_puntos_no_dan_mas_intentos(self):
        self.fallar(3)
        self.fallar(2, "1.023.456.789")
        self.ingresar("1 023 456 789")
        self.assertFalse(self.entro())

    def test_a_los_15_minutos_entra_y_se_empieza_de_cero(self):
        self.fallar(5)
        pasan(10)
        self.fallar(3)  # durante el bloqueo no se alarga
        pasan(6)
        self.assertNotContains(self.fallar(1), AVISO)
        self.ingresar()
        self.assertTrue(self.entro())

    def test_entrar_bien_reinicia_la_cuenta(self):
        self.fallar(4)
        self.ingresar()
        self.assertTrue(self.entro())
        self.client.logout()
        self.assertNotContains(self.fallar(4), AVISO)

    def test_otro_documento_no_se_afecta(self):
        crear_usuario(R.INFO, documento="2023456789")
        self.fallar(5)
        self.ingresar("2023456789")
        self.assertTrue(self.entro())

    def test_documento_que_no_existe_se_comporta_igual(self):
        self.assertContains(self.fallar(5, "99999999"), "Espera 15 minutos")

    def test_no_guarda_lo_que_no_parece_un_documento(self):
        self.fallar(1, "mi-clave-secreta")
        self.assertFalse(IntentoFallido.objects.exists())

    def test_borra_los_intentos_viejos(self):
        self.fallar(1, "99999999")
        pasan(60 * 25)
        self.fallar(1)
        self.assertEqual(list(IntentoFallido.objects.values_list("documento", flat=True)), [DOC])

    def test_admin_de_django_tiene_el_mismo_limite(self):
        Usuario.objects.create_superuser("55555555", CLAVE, nombre="Dueño")
        datos = {"username": "55555555", "password": "equivocada"}
        for _ in range(5):
            respuesta = self.client.post(reverse("admin:login"), datos)
        self.assertContains(respuesta, AVISO)
        self.client.post(reverse("admin:login"), {**datos, "password": CLAVE})
        self.assertFalse(self.entro())

    def test_crear_contrasena_con_el_enlace_desbloquea(self):
        self.fallar(5)
        solicitud = self.client.get(reverse("login")).wsgi_request
        ruta = enlace_crear_contrasena(solicitud, self.usuario).removeprefix("http://testserver")
        formulario = self.client.get(ruta).url
        nueva = "otra-clave-larga-456"
        self.client.post(formulario, {"new_password1": nueva, "new_password2": nueva})
        self.ingresar(clave=nueva)
        self.assertTrue(self.entro())


class DesbloquearTests(TestCase):
    def setUp(self):
        self.usuario = crear_usuario(R.GESTION, documento=DOC)
        for _ in range(intentos.MAXIMO):
            intentos.registrar_fallo(DOC)
        self.ruta = reverse("usuario_desbloquear", args=[self.usuario.pk])

    def test_super_admin_ve_el_bloqueo_y_lo_quita(self):
        self.client.force_login(crear_usuario(R.SUPER_ADMIN))
        pagina = self.client.get(reverse("usuarios"))
        self.assertContains(pagina, "Bloqueado")
        self.assertContains(pagina, self.ruta)
        self.assertRedirects(self.client.post(self.ruta), reverse("usuarios"))
        self.assertEqual(intentos.minutos_de_bloqueo(DOC), 0)
        self.assertNotContains(self.client.get(reverse("usuarios")), self.ruta)

    def test_admin_no_puede_desbloquear(self):
        self.client.force_login(crear_usuario(R.ADMIN))
        self.assertEqual(self.client.post(self.ruta).status_code, 403)
        self.assertTrue(intentos.minutos_de_bloqueo(DOC))
