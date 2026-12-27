import re
from datetime import time, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from operacion.models import Pedido
from operacion.tests.utils import crear_empleado, crear_producto
from personas.models import Cliente
from usuarios.models import Usuario

from .utils import crear_usuario

R = Usuario.Rol


class ConfirmacionesPropiasTests(TestCase):
    """Nada de confirm(), alert() ni prompt() del navegador: la app usa su propio popup."""

    def test_sin_dialogos_del_navegador(self):
        raiz = Path(settings.BASE_DIR)
        archivos = list((raiz / "templates").rglob("*.html")) + list((raiz / "static" / "js").glob("*.js"))
        patron = re.compile(r"(?<![\w.])(confirm|alert|prompt)\(")
        for archivo in archivos:
            texto = "\n".join(l for l in archivo.read_text().splitlines() if not l.strip().startswith(("//", "{#", "*")))
            texto = re.sub(r"{% comment %}.*?{% endcomment %}", "", texto, flags=re.S)
            with self.subTest(archivo=archivo.name):
                self.assertIsNone(patron.search(texto))

    def test_cancelar_pedido_pide_confirmacion_propia(self):
        gestion = crear_usuario(R.GESTION)
        cliente = Cliente(primer_nombre="Marta", primer_apellido="Prueba")
        cliente.registrar_autor(gestion)
        cliente.save()
        pedido = Pedido(producto=crear_producto(gestion), cantidad=Decimal("2"), fecha_entrega=timezone.localdate() + timedelta(days=2),
                        hora_entrega=time(8, 0), cliente=cliente, empleado=crear_empleado(gestion))
        pedido.registrar_autor(gestion)
        pedido.save()
        self.client.force_login(gestion)
        pagina = self.client.get(reverse("calendario"), {"mes": f"{pedido.fecha_entrega:%Y-%m}"})
        self.assertContains(pagina, f'data-confirmar-titulo="Cancelar pedido {pedido.codigo}"')
        self.assertContains(pagina, 'data-confirmar-boton="Sí, cancelar pedido"')
        self.assertContains(pagina, '<dialog id="confirmacion"')

    def test_cerrar_sesion_pide_confirmacion(self):
        self.client.force_login(crear_usuario(R.GESTION))
        pagina = self.client.get(reverse("calendario"))
        self.assertContains(pagina, f'action="{reverse("logout")}" data-confirmar="¿Seguro que deseas cerrar sesión?"')
        self.assertContains(pagina, 'data-confirmar-titulo="Cerrar sesión"')
        self.assertContains(pagina, 'data-confirmar-boton="Sí, cerrar sesión"')

    def test_eliminar_y_desactivar(self):
        admin = crear_usuario(R.SUPER_ADMIN)
        crear_producto(admin)
        crear_usuario(R.GESTION)  # alguien distinto a quien entra: a sí mismo no se desactiva
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("productos")), 'data-confirmar-boton="Sí, eliminar"')
        self.assertContains(self.client.get(reverse("usuarios")), 'data-confirmar-boton="Sí, desactivar"')
