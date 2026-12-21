from decimal import Decimal

from django.test import SimpleTestCase

from operacion.calculos import comision, valor_linea


class CalculosTests(SimpleTestCase):
    def test_valor_linea(self):
        self.assertEqual(valor_linea(50, 2000), 100000)
        self.assertEqual(valor_linea(Decimal("10"), 1800), 18000)
        self.assertEqual(valor_linea(Decimal("2.5"), 1800), 4500)
        self.assertEqual(valor_linea(Decimal("0.33"), 1000), 330)
        self.assertEqual(valor_linea(Decimal("1.005"), 1000), 1005)

    def test_comision_del_mockup(self):
        # Despachos de Carlos: $127.000 × 20% = $25.400 (mockup 02).
        self.assertEqual(comision(127000, Decimal("20")), 25400)
        # Caso B de las reglas: $80.800 × 20% = $16.160.
        self.assertEqual(comision(80800, Decimal("20.00")), 16160)

    def test_comision_redondea_al_peso(self):
        self.assertEqual(comision(1001, Decimal("12.5")), 125)  # 125,125
        self.assertEqual(comision(1004, Decimal("12.5")), 126)  # 125,5 -> 126
