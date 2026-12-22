from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.tests.utils import crear_usuario
from operacion import entregas, servicios
from usuarios.models import Usuario

from .utils import crear_empleado, crear_producto

R = Usuario.Rol
DISPARADOR = "every 30s [puedeRefrescar()]"


class EnVivoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)
        cls.paquete = crear_producto(cls.gestion)

    def setUp(self):
        self.client.force_login(self.gestion)

    def test_en_reparto_y_calendario_se_refrescan_cada_30_s(self):
        for url in ("en_reparto", "calendario"):
            with self.subTest(url=url):
                pagina = self.client.get(reverse(url))
                self.assertContains(pagina, DISPARADOR)
                self.assertContains(pagina, 'hx-disinherit="*"')  # los popups de adentro no heredan el refresco
                self.assertContains(pagina, "En vivo · se actualiza cada 30 s")

    def test_info_tambien_ve_en_reparto_en_vivo(self):
        self.client.force_login(crear_usuario(R.INFO))
        self.assertContains(self.client.get(reverse("en_reparto")), DISPARADOR)

    def test_entregas_avisa_en_vez_de_recargar(self):
        pagina = self.client.get(reverse("entregas"))
        self.assertNotContains(pagina, DISPARADOR)
        self.assertContains(pagina, 'id="aviso-cambios"')
        self.assertContains(pagina, "En vivo · revisando cambios")
        self.assertContains(pagina, f'data-version="{entregas.version()}"')

    def test_la_version_cambia_con_un_despacho(self):
        antes = self.client.get(reverse("entregas_version")).json()["version"]
        item = servicios.agregar_item(self.carlos, timezone.localdate(), self.paquete, Decimal("5"), self.gestion)
        servicios.despachar(item.despacho, self.gestion)
        despues = self.client.get(reverse("entregas_version")).json()["version"]
        self.assertNotEqual(antes, despues)
        self.assertEqual(despues, self.client.get(reverse("entregas_version")).json()["version"])  # estable sin cambios

    def test_version_solo_para_quien_ve_entregas(self):
        self.client.force_login(crear_usuario(R.INFO))
        self.assertEqual(self.client.get(reverse("entregas_version")).status_code, 403)


class CorreccionesEnVivoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)

    def setUp(self):
        self.client.force_login(self.gestion)

    def test_volver_a_la_pestana_tambien_respeta_popups(self):
        pagina = self.client.get(reverse("calendario"))
        self.assertContains(pagina, "visibilitychange[!document.hidden && puedeRefrescar()] from:document")
        self.assertContains(pagina, "data-en-vivo")

    def test_el_refresco_no_consume_los_mensajes(self):
        from datetime import time, timedelta

        from operacion.models import Pedido
        from personas.models import Cliente

        cliente = Cliente(primer_nombre="Marta", primer_apellido="Prueba")
        cliente.registrar_autor(self.gestion)
        cliente.save()
        pedido = Pedido(producto=crear_producto(self.gestion), cantidad=Decimal("1"), hora_entrega=time(8, 0),
                        fecha_entrega=timezone.localdate() + timedelta(days=2), cliente=cliente,
                        empleado=crear_empleado(self.gestion))
        pedido.registrar_autor(self.gestion)
        pedido.save()
        # Cancelar en «otra pestaña»: deja el mensaje pendiente (no se sigue la redirección).
        self.client.post(reverse("pedido_cancelar", args=[pedido.pk]))
        refresco = self.client.get(reverse("calendario"), HTTP_HX_REQUEST="true", HTTP_X_EN_VIVO="1")
        self.assertNotContains(refresco, f"Pedido {pedido.codigo} cancelado.")
        self.assertContains(self.client.get(reverse("calendario")), f"Pedido {pedido.codigo} cancelado.")  # sigue pendiente

    def test_actualizar_en_entregas_va_a_la_vista(self):
        self.assertContains(self.client.get(reverse("entregas")), f'href="{reverse("entregas")}')
