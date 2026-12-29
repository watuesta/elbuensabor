import re

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from ayuda.guias import GUIAS, PRIMEROS_PASOS
from ayuda.modelo import medidas
from ayuda.templatetags.ayuda import negritas
from core.permisos import MENU, PERMISOS, menu_para, puede
from core.tests.utils import crear_usuario
from usuarios.models import Usuario

R = Usuario.Rol


def capturas():
    for guia in GUIAS.values():
        for tarea in guia.tareas:
            for paso in tarea.pasos:
                if paso.captura:
                    yield paso.captura
                    if paso.captura.info:
                        yield paso.captura.info


class ContenidoTests(SimpleTestCase):
    def test_cada_modulo_del_menu_tiene_guia(self):
        self.assertEqual(set(GUIAS), {e.vista for e in MENU} | {PRIMEROS_PASOS})

    def test_los_permisos_citados_existen(self):
        for guia in GUIAS.values():
            for parte in (*guia.tareas, *(p for t in guia.tareas for p in t.pasos)):
                if parte.permiso:
                    vista, accion = parte.permiso
                    self.assertIn(accion, PERMISOS[vista], parte)

    def test_las_imagenes_existen_con_medidas_y_texto_alternativo(self):
        for captura in capturas():
            self.assertTrue(captura.alt, captura.archivo)
            for nombre in captura.nombres:
                with self.subTest(imagen=nombre):
                    self.assertIsNotNone(finders.find(f"ayuda/{nombre}.webp"))
                    self.assertIn(nombre, medidas())

    def test_no_sobran_imagenes(self):
        self.assertEqual({n for c in capturas() for n in c.nombres}, set(medidas()))

    def test_las_anclas_no_se_repiten(self):
        for guia in GUIAS.values():
            anclas = [t.ancla for t in guia.tareas]
            self.assertEqual(len(anclas), len(set(anclas)), guia.vista)

    def test_negritas_escapa_lo_demas(self):
        self.assertEqual(negritas("Toca **Ver** <b>"), "Toca <strong>Ver</strong> &lt;b&gt;")


class AccesoTests(TestCase):
    def entrar(self, rol):
        usuario = crear_usuario(rol)
        self.client.force_login(usuario)
        return usuario

    def guia(self, vista):
        return self.client.get(reverse("ayuda_guia", args=[GUIAS[vista].slug]))

    def test_sin_sesion_pide_ingresar(self):
        for url in (reverse("ayuda"), reverse("ayuda_guia", args=["despachos"])):
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_el_enlace_va_antes_de_cerrar_sesion(self):
        for rol, inicio in ((R.SUPER_ADMIN, "resumen"), (R.ADMIN, "resumen"), (R.GESTION, "despachos"), (R.INFO, "calendario")):
            with self.subTest(rol=rol):
                self.entrar(rol)
                html = self.client.get(reverse(inicio)).content.decode()
                menu = re.search(r'<details class="usuario".*?</details>', html, re.S).group(0)
                self.assertLess(menu.index(f'href="{reverse("ayuda")}"'), menu.index(f'action="{reverse("logout")}"'))

    def test_cada_rol_ve_solo_sus_modulos(self):
        for rol in R.values:
            usuario = self.entrar(rol)
            indice = self.client.get(reverse("ayuda")).content.decode()
            esperados = {GUIAS[e.vista].slug for _, entradas in menu_para(usuario) for e in entradas}
            encontrados = set(re.findall(r'href="/ayuda/([\w-]+)/"', indice))
            self.assertEqual(encontrados, esperados | {GUIAS[PRIMEROS_PASOS].slug}, rol)
            for vista in GUIAS:
                with self.subTest(rol=rol, vista=vista):
                    permitido = vista == PRIMEROS_PASOS or puede(usuario, vista)
                    self.assertEqual(self.guia(vista).status_code, 200 if permitido else 403)

    def test_las_vecinas_son_guias_permitidas(self):
        usuario = self.entrar(R.INFO)
        for vista in ("en_reparto", "calendario"):
            slugs = set(re.findall(r'href="/ayuda/([\w-]+)/"', self.guia(vista).content.decode()))
            for guia in GUIAS.values():
                if guia.slug in slugs:
                    self.assertTrue(guia.visible_para(usuario), guia.slug)

    def test_modulo_que_no_existe(self):
        self.entrar(R.SUPER_ADMIN)
        self.assertEqual(self.client.get("/ayuda/no-existe/").status_code, 404)

    def test_un_usuario_sin_rol_valido_no_entra(self):
        usuario = self.entrar(R.INFO)
        Usuario.objects.filter(pk=usuario.pk).update(rol="")
        self.assertEqual(self.client.get(reverse("ayuda")).status_code, 403)

    def test_las_tareas_dependen_de_la_accion(self):
        casos = [
            ("productos", "Cambiar el costo u otro dato", {R.SUPER_ADMIN, R.ADMIN}),
            ("productos", "Crear un producto", {R.SUPER_ADMIN, R.ADMIN, R.GESTION}),
            ("empleados", "Cambiar el porcentaje de ganancia", {R.SUPER_ADMIN, R.ADMIN}),
            ("usuarios", "Crear un usuario", {R.SUPER_ADMIN}),
            ("entregas", "Reabrir una entrega", {R.SUPER_ADMIN}),
            ("reportes", "Ver los reportes de Finanzas", {R.SUPER_ADMIN, R.ADMIN}),
            ("calendario", "Asignar el pedido al repartidor", {R.SUPER_ADMIN, R.ADMIN, R.GESTION}),
            ("calendario", "Programar un pedido", set(R)),
            ("en_reparto", "Agregar un crédito", set(R)),
            ("en_reparto", "Marcar un crédito como cobrado", {R.SUPER_ADMIN, R.ADMIN, R.GESTION}),
        ]
        for rol in R:
            self.entrar(rol)
            for vista, titulo, roles in casos:
                with self.subTest(rol=rol, tarea=titulo):
                    self.assertEqual(titulo in self.guia(vista).content.decode(), rol in roles)

    def test_info_ve_sus_propias_capturas(self):
        for rol, es_info in ((R.INFO, True), (R.GESTION, False)):
            self.entrar(rol)
            for vista, imagen in (("calendario", "calendario/mes"), ("en_reparto", "en-reparto/tarjetas")):
                html = self.guia(vista).content.decode()
                self.assertEqual(f"{imagen}-info.webp" in html, es_info)
                self.assertEqual(f"{imagen}.webp" in html, not es_info)

    def test_info_no_lee_sobre_ver_detalle(self):
        self.entrar(R.INFO)
        self.assertNotContains(self.guia("en_reparto"), "Ver detalle")
