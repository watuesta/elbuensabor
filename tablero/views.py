from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from core.permisos import requiere_permiso
from operacion.views_entregas import url_entregas

from . import kpis


def urls_alertas():
    """Adónde lleva cada alerta de «Para atender»: la vista donde se resuelve."""
    return {
        "juntos": lambda empleado: url_entregas(juntos=empleado.pk),
        "credito": lambda credito: url_entregas(fecha=credito.cuenta.despacho.fecha, pestana="dia", cuenta=credito.cuenta_id),
        "calendario": reverse("calendario"),
        "productos": reverse("productos"),
    }


@requiere_permiso("resumen")
def resumen(request):
    periodo = request.GET.get("periodo", "hoy")
    if periodo not in kpis.PERIODOS:
        periodo = "hoy"
    hoy = timezone.localdate()
    contexto = kpis.resumen(periodo, hoy, urls_alertas())
    contexto.update({"hoy": hoy, "ahora": timezone.localtime()})
    return render(request, "tablero/resumen.html", contexto)
