from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.tests.utils import crear_usuario
from operacion import entregas, servicios, ventas
from operacion.models import Recepcion
from operacion.tests.utils import crear_empleado, crear_producto
from tablero import reportes
from tablero.views import periodo_reporte
from usuarios.models import Usuario

R = Usuario.Rol


class ReportesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.admin = crear_usuario(R.ADMIN)
        cls.carlos = crear_empleado(cls.gestion)  # 20 %
        cls.paquete = crear_producto(cls.gestion)  # $2.000
        cls.hoy = timezone.localdate()
        item = servicios.agregar_item(cls.carlos, cls.hoy, cls.paquete, Decimal("50"), cls.gestion)
        servicios.despachar(item.despacho, cls.gestion)
        entregas.guardar_devoluciones(item.despacho.cuenta, {item.pk: Decimal("5")}, cls.gestion)
        entregas.recibir_cuentas([item.despacho.cuenta], "ACUMULAR", 90000, "EFECTIVO", cls.gestion)
        ventas.registrar_venta(cls.hoy, cls.carlos, None, "EFECTIVO", [(cls.paquete, Decimal("10"))], cls.gestion)
        ventas.registrar_venta(cls.hoy, None, None, "TRANSFERENCIA", [(cls.paquete, Decimal("2.5"))], cls.gestion)

    def generar(self, clave):
        return reportes.POR_CLAVE[clave].funcion(self.hoy, self.hoy, self.hoy)

    def test_ventas_por_vendedor(self):
        reporte = self.generar("ventas-vendedor")
        filas = {f[0]: f[1:] for f in reporte.filas}
        # Entregado, devuelto, vendido en despachos, ventas genéricas, total, ganancia.
        self.assertEqual(filas["Carlos Prueba"], [100000, 10000, 90000, 20000, 110000, 18000 + 4000])
        self.assertEqual(filas["Ventas directas (sin vendedor)"][3:5], [5000, 5000])
        self.assertEqual(reporte.totales[5], 115000)

    def test_ventas_por_producto_y_por_dia(self):
        producto = self.generar("ventas-producto")
        self.assertEqual(producto.filas[0][2:], [Decimal("57.5"), "und", 115000])
        dia = self.generar("ventas-dia")
        self.assertEqual(dia.filas, [[self.hoy, 90000, 25000, 115000, 22000]])

    def test_comisiones_y_resultados(self):
        comisiones = self.generar("comisiones")
        self.assertEqual(comisiones.filas, [["Carlos Prueba", 22000, 18000, 4000, 0, 0, 22000, 0]])
        resultados = self.generar("resultados")
        self.assertEqual(resultados.totales, ["Utilidad estimada", 115000 - 22000])

    def test_reportes_muestran_el_apodo(self):
        self.carlos.apodo = "Memín"
        self.carlos.save()
        self.assertEqual(self.generar("comisiones").filas[0][0], "Carlos Prueba (Memín)")
        self.assertEqual(self.generar("ventas-vendedor").filas[0][0], "Carlos Prueba (Memín)")

    def test_vista_y_csv(self):
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("reportes"), {"reporte": "ventas-vendedor", "atajo": "hoy"})
        self.assertContains(pagina, "Ventas por vendedor")
        self.assertContains(pagina, "$110.000")
        csv = self.client.get(reverse("reportes"), {"reporte": "ventas-producto", "atajo": "hoy", "formato": "csv"})
        self.assertEqual(csv["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", csv["Content-Disposition"])
        texto = csv.content.decode("utf-8")
        self.assertTrue(texto.startswith("\ufeffProducto;Tipo;"))
        self.assertIn(";57,5;und;115000", texto)  # coma decimal para Excel en español

    def test_csv_no_deja_formulas(self):
        from tablero.views import celda_csv

        self.assertEqual(celda_csv('=HYPERLINK("x")', reportes.TEXTO), "'=HYPERLINK(\"x\")")
        self.assertEqual(celda_csv("-5 kg", reportes.TEXTO), "'-5 kg")
        self.assertEqual(celda_csv(-5000, reportes.PESOS), -5000)  # los números negativos sí son números

    def test_finanzas_solo_para_admins(self):
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("reportes"), {"reporte": "resultados"})
        self.assertNotContains(pagina, "Estado de resultados")  # cae en el primer reporte que sí puede ver
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("reportes"), {"reporte": "resultados"}), "Utilidad estimada")

    def test_info_no_entra(self):
        self.client.force_login(crear_usuario(R.INFO))
        self.assertEqual(self.client.get(reverse("reportes")).status_code, 403)

    def test_un_cierre_de_noche_sale_con_su_fecha_de_colombia(self):
        hoy = timezone.localdate()
        noche = timezone.make_aware(datetime.combine(hoy, time(20, 0)))  # en UTC ya es mañana
        Recepcion.objects.update(creado_en=noche)
        self.assertEqual([f[0] for f in reportes.cuentas_recibidas(hoy, hoy, hoy).filas], [hoy])


class PeriodoTests(TestCase):
    def test_atajos_y_fechas(self):
        hoy = date(2026, 12, 20)
        self.assertEqual(periodo_reporte({"atajo": "mes-anterior"}, hoy), (date(2026, 11, 1), date(2026, 11, 30), "mes-anterior"))
        self.assertEqual(periodo_reporte({"atajo": "semana"}, hoy)[:2], (date(2026, 12, 14), hoy))
        self.assertEqual(periodo_reporte({"desde": "2026-12-10", "hasta": "2026-12-01"}, hoy)[:2], (date(2026, 12, 1), date(2026, 12, 10)))
        self.assertEqual(periodo_reporte({"desde": "x"}, hoy)[:2], (date(2026, 12, 1), hoy))
        # Las fechas escritas ganan aunque el chip de un atajo siga marcado.
        self.assertEqual(periodo_reporte({"atajo": "mes", "desde": "2026-11-05", "hasta": "2026-11-20"}, hoy),
                         (date(2026, 11, 5), date(2026, 11, 20), ""))
        self.assertEqual(periodo_reporte({"desde": "2026-11-01", "hasta": "2026-11-30"}, hoy)[2], "mes-anterior")
        desde, hasta, _ = periodo_reporte({"desde": "2020-01-01", "hasta": "2026-12-20"}, hoy)
        self.assertEqual(hasta - desde, timedelta(days=400))


class PaginacionYExcelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.carlos = crear_empleado(cls.gestion)
        cls.hoy = timezone.localdate()
        # 23 productos distintos en un despacho: 23 filas en el reporte de despachos.
        for n in range(23):
            producto = crear_producto(cls.gestion, f"PRODUCTO {n:02d}", costo=1000)
            servicios.agregar_item(cls.carlos, cls.hoy, producto, Decimal("1"), cls.gestion)

    def setUp(self):
        self.client.force_login(self.gestion)

    def pedir(self, **extra):
        return self.client.get(reverse("reportes"), {"reporte": "despachos", "atajo": "hoy", **extra})

    def despachar(self):
        from operacion.models import Despacho

        servicios.despachar(Despacho.objects.get(), self.gestion)

    def test_diez_filas_por_pagina_y_totales_completos(self):
        self.despachar()
        primera = self.pedir()
        self.assertEqual(len(primera.context["filas"]), 10)
        self.assertContains(primera, "Filas 1–10 de 23")
        self.assertContains(primera, "$23.000")  # el total es de todo el periodo
        self.assertContains(primera, "Para imprimir todo")  # aviso que solo sale al imprimir
        tercera = self.pedir(pagina=3)
        self.assertContains(tercera, '<span class="paginacion__boton paginacion__boton--actual" aria-current="page">3</span>')
        self.assertEqual(len(tercera.context["filas"]), 3)
        self.assertEqual(len(self.pedir(pagina=99).context["filas"]), 3)  # fuera de rango: la última

    def test_imprimir_trae_todo(self):
        self.despachar()
        pagina = self.pedir(imprimir="1")
        self.assertEqual(len(pagina.context["filas"]), 23)
        self.assertContains(pagina, "window.print()")
        self.assertNotContains(pagina, "Filas 1–10")

    def test_excel_con_marca(self):
        from io import BytesIO

        from openpyxl import load_workbook

        self.despachar()
        respuesta = self.pedir(formato="xlsx")
        self.assertEqual(respuesta["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn(".xlsx", respuesta["Content-Disposition"])
        hoja = load_workbook(BytesIO(respuesta.content)).active
        self.assertEqual(hoja.title, "Despachos")
        self.assertEqual(hoja["A1"].value, "Arepas El Buen Sabor del Tolima")
        self.assertEqual(hoja["A1"].fill.start_color.rgb[-6:], "7A0E1D")
        self.assertEqual(hoja["A5"].value, "Fecha")
        self.assertEqual(hoja.max_row, 5 + 23 + 1)  # encabezado, 23 filas y totales: todo, sin paginar
        self.assertEqual(hoja.cell(row=29, column=9).value, 23000)

    def test_excel_no_deja_formulas(self):
        from tablero import excel

        reporte = reportes.Reporte("Prueba", "", [reportes.Columna("Cliente"), reportes.Columna("Valor", reportes.PESOS),
                                                  reportes.Columna("Cantidad", reportes.NUMERO)],
                                   [['=HYPERLINK("x")', -5000, Decimal("2")], ["Gas\x0bcocina", 1000, Decimal("2.5")]],
                                   usa_periodo=False)
        from io import BytesIO

        from openpyxl import load_workbook

        hoja = load_workbook(BytesIO(excel.libro(reporte, self.hoy, self.hoy, timezone.localtime(), "Prueba"))).active
        self.assertEqual(hoja["A6"].data_type, "s")
        self.assertEqual(hoja["A6"].value, '=HYPERLINK("x")')
        self.assertEqual(hoja["B6"].value, -5000)
        self.assertEqual(hoja["A7"].value, "Gascocina")  # sin el carácter de control
        self.assertEqual((hoja["C6"].number_format, hoja["C7"].number_format), ("#,##0", "#,##0.0#"))
        self.assertIn("A hoy,", hoja["A3"].value)
