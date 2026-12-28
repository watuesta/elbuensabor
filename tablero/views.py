import csv
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from core.paginacion import paginar
from core.permisos import requiere_permiso
from operacion.views_calendario import leer_mes, mover_mes
from operacion.views_entregas import url_entregas

from . import excel, kpis, reportes


def urls_alertas():
    """Adónde lleva cada alerta de «Para atender»: la vista donde se resuelve."""
    return {
        "juntos": lambda empleado: url_entregas(juntos=empleado.pk),
        "credito": lambda credito: url_entregas(fecha=credito.cuenta.despacho.fecha, pestana="dia", cuenta=credito.cuenta_id),
        "calendario": reverse("calendario"),
        "productos": reverse("productos"),
        "movimiento": lambda movimiento: reverse("movimiento_caja", args=[movimiento.pk]),
        # Compras o gastos por pagar: la lista de lo pendiente de todos los meses.
        "factura": lambda factura: f"{reverse('compras' if factura._meta.model_name == 'compra' else 'gastos')}?estado=por_pagar",
    }


@requiere_permiso("resumen")
def resumen(request):
    periodo = request.GET.get("periodo", "hoy")
    if periodo not in kpis.PERIODOS:
        periodo = "hoy"
    hoy = timezone.localdate()
    actual = hoy.replace(day=1)
    pasado = None
    if "mes" in request.GET:  # ?mes=AAAA-MM; el mes en curso, uno futuro o algo mal escrito es «Mes»
        periodo = "mes"
        pedido = leer_mes(request.GET["mes"])
        pasado = pedido if pedido < actual else None
    contexto = kpis.resumen(periodo, hoy, urls_alertas(), mes=pasado)
    visto = pasado or actual
    siguiente = mover_mes(visto, 1)
    contexto.update({
        "hoy": hoy,
        "ahora": timezone.localtime(),
        "mes": visto,
        "url_mes_anterior": f"?mes={mover_mes(visto, -1):%Y-%m}",
        # No se navega al futuro, y volver al mes en curso es volver a «Mes».
        "url_mes_siguiente": "" if not pasado else ("?periodo=mes" if siguiente == actual else f"?mes={siguiente:%Y-%m}"),
    })
    return render(request, "tablero/resumen.html", contexto)


# ───────── Reportes ─────────

ATAJOS = {"hoy": "Hoy", "semana": "Esta semana", "mes": "Este mes", "mes-anterior": "Mes pasado"}
MAX_DIAS = 400
FILAS_POR_PAGINA = 10  # un año y algo: suficiente para comparar y sin consultas eternas


def rango_atajo(atajo, hoy):
    if atajo == "mes-anterior":
        hasta = hoy.replace(day=1) - timedelta(days=1)
        return hasta.replace(day=1), hasta
    return kpis.rango_periodo(atajo, hoy)


def periodo_reporte(datos, hoy):
    """(desde, hasta, atajo). Las fechas escritas ganan sobre el atajo; sin nada, el mes en curso."""
    try:
        desde, hasta = date.fromisoformat(datos.get("desde", "")), date.fromisoformat(datos.get("hasta", ""))
    except ValueError:
        atajo = datos.get("atajo") if datos.get("atajo") in ATAJOS else "mes"
        return (*rango_atajo(atajo, hoy), atajo)
    if desde > hasta:
        desde, hasta = hasta, desde
    desde = max(desde, hasta - timedelta(days=MAX_DIAS))
    # Si las fechas coinciden con un atajo, su chip sale marcado.
    atajo = next((a for a in ATAJOS if rango_atajo(a, hoy) == (desde, hasta)), "")
    return desde, hasta, atajo


def celda_csv(valor, tipo):
    if valor is None:
        return ""
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + valor  # que Excel no lo tome como fórmula (nombres, notas y detalles los escribe la gente)
    if tipo == reportes.FECHA and isinstance(valor, date):
        return f"{valor:%d/%m/%Y}"
    if isinstance(valor, Decimal):
        return f"{valor.normalize():f}".replace(".", ",")  # Excel en español usa coma decimal
    return valor


def descargar_csv(reporte, clave, desde, hasta):
    respuesta = HttpResponse(content_type="text/csv; charset=utf-8")
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre_archivo(reporte, clave, desde, hasta, "csv")}"'
    respuesta.write("\ufeff")  # BOM: Excel abre las tildes bien
    escritor = csv.writer(respuesta, delimiter=";")
    escritor.writerow([c.titulo for c in reporte.columnas])
    for fila in reporte.filas:
        escritor.writerow([celda_csv(v, c.tipo) for v, c in zip(fila, reporte.columnas)])
    if reporte.totales:
        escritor.writerow([celda_csv(v, c.tipo) for v, c in zip(reporte.totales, reporte.columnas)])
    return respuesta


def nombre_archivo(reporte, clave, desde, hasta, extension):
    if reporte.usa_periodo:
        return f"{clave}_{desde:%Y-%m-%d}_{hasta:%Y-%m-%d}.{extension}"
    return f"{clave}_{timezone.localdate():%Y-%m-%d}.{extension}"  # «a hoy»: no depende del periodo


def descargar_xlsx(reporte, clave, desde, hasta, usuario):
    respuesta = HttpResponse(
        excel.libro(reporte, desde, hasta, timezone.localtime(), usuario, timezone.localdate()),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre_archivo(reporte, clave, desde, hasta, "xlsx")}"'
    return respuesta


@requiere_permiso("reportes")
def reportes_vista(request):
    hoy = timezone.localdate()
    disponibles = reportes.disponibles(request.user)
    tipo = next((r for r in disponibles if r.clave == request.GET.get("reporte")), disponibles[0])
    desde, hasta, atajo = periodo_reporte(request.GET, hoy)
    reporte = tipo.funcion(desde, hasta, hoy)
    formato = request.GET.get("formato")
    if formato == "csv":
        return descargar_csv(reporte, tipo.clave, desde, hasta)
    if formato == "xlsx":
        return descargar_xlsx(reporte, tipo.clave, desde, hasta, request.user)
    # En pantalla, de a FILAS_POR_PAGINA; para imprimir (?imprimir=1), todo el reporte.
    imprimir = request.GET.get("imprimir") == "1"
    pagina, rango_paginas = None, []
    if not imprimir:
        pagina, rango_paginas = paginar(reporte.filas, request.GET.get("pagina"), FILAS_POR_PAGINA)
    grupos = {}
    for r in disponibles:
        grupos.setdefault(r.grupo, []).append(r)
    consulta = {"reporte": tipo.clave, "desde": desde.isoformat(), "hasta": hasta.isoformat()}
    return render(
        request,
        "tablero/reportes.html",
        {
            "grupos": grupos,
            "tipo": tipo,
            "reporte": reporte,
            "desde": desde,
            "hasta": hasta,
            "atajo": atajo,
            "atajos": ATAJOS,
            "hoy": hoy,
            "ahora": timezone.localtime(),
            "filas": pagina.object_list if pagina else reporte.filas,
            "pagina": pagina,
            "rango_paginas": rango_paginas,
            "imprimir": imprimir,
            "consulta_qs": urlencode(consulta),
            "url_csv": f"?{urlencode({**consulta, 'formato': 'csv'})}",
            "url_xlsx": f"?{urlencode({**consulta, 'formato': 'xlsx'})}",
            "url_imprimir": f"?{urlencode({**consulta, 'imprimir': '1'})}",
            "periodo_qs": urlencode({"desde": desde.isoformat(), "hasta": hasta.isoformat()}),
        },
    )
