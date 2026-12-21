from decimal import Decimal

from django.template import Context, Template
from django.test import SimpleTestCase

from core.formato import formato_cop


class FormatoCopTests(SimpleTestCase):
    def test_casos(self):
        casos = {
            127000: "$127.000",
            44640: "$44.640",
            0: "$0",
            999: "$999",
            3477400: "$3.477.400",
            -20000: "-$20.000",
            Decimal("16160.00"): "$16.160",
            Decimal("0.5"): "$1",
            "362200": "$362.200",
            None: "—",
        }
        for valor, esperado in casos.items():
            with self.subTest(valor=valor):
                self.assertEqual(formato_cop(valor), esperado)

    def test_filtro_de_plantilla(self):
        html = Template("{% load formato %}{{ v|cop }}").render(Context({"v": 235200}))
        self.assertEqual(html, "$235.200")


class EstaticoTests(SimpleTestCase):
    def test_en_desarrollo_agrega_la_version(self):
        from django.template import Context, Template
        from django.test import override_settings

        plantilla = Template("{% load formato %}{% estatico 'css/app.css' %}")
        with override_settings(DEBUG=True):
            self.assertRegex(plantilla.render(Context()), r"/static/css/app\.css\?v=\d+$")
        with override_settings(DEBUG=False):
            self.assertNotIn("?v=", plantilla.render(Context()))
