from datetime import date

from django.test import SimpleTestCase

from core.festivos import es_festivo, festivos_entre, nombre_festivo


class FestivosTests(SimpleTestCase):
    def test_festivos_del_mockup(self):
        self.assertIn("Inmaculada", nombre_festivo(date(2026, 12, 8)))
        self.assertEqual(nombre_festivo(date(2026, 12, 25)), "Navidad")
        self.assertEqual(nombre_festivo(date(2027, 1, 1)), "Año Nuevo")

    def test_dia_normal(self):
        self.assertFalse(es_festivo(date(2026, 12, 19)))
        self.assertIsNone(nombre_festivo(date(2026, 12, 19)))

    def test_ley_emiliani_mueve_reyes_al_lunes(self):
        # 6 ene 2027 es miércoles: el festivo de Reyes pasa al lunes 11.
        self.assertFalse(es_festivo(date(2027, 1, 6)))
        self.assertTrue(es_festivo(date(2027, 1, 11)))

    def test_rango_que_cruza_el_anio(self):
        rango = festivos_entre(date(2026, 12, 1), date(2027, 1, 15))
        self.assertEqual(list(rango), [date(2026, 12, 8), date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 11)])
