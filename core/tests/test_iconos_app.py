import json

from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.test import TestCase
from django.urls import reverse

from usuarios.models import Usuario

from .utils import crear_usuario


class IconosAppTests(TestCase):
    """Sin estos enlaces, el celular inventa el ícono del acceso directo con la primera letra del título."""

    def test_ingreso_y_paginas_internas_los_declaran(self):
        ingreso = self.client.get(reverse("login"))
        self.client.force_login(crear_usuario(Usuario.Rol.ADMIN))
        interna = self.client.get(reverse("resumen"))
        for pagina in (ingreso, interna):
            self.assertContains(pagina, f'rel="apple-touch-icon" href="{static("img/apple-touch-icon.png")}"')
            self.assertContains(pagina, f'rel="manifest" href="{static("manifest.webmanifest")}"')

    def test_los_archivos_existen(self):
        with open(finders.find("manifest.webmanifest"), encoding="utf-8") as archivo:
            manifest = json.load(archivo)
        for ruta in ["img/apple-touch-icon.png", *(icono["src"] for icono in manifest["icons"])]:
            self.assertIsNotNone(finders.find(ruta), ruta)
