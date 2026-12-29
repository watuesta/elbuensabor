from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render

from core.permisos import INICIO_POR_ROL, menu_para

from .buscador import LARGO_MAXIMO, buscar, palabras_de
from .guias import GUIAS, PRIMEROS_PASOS


def _exigir_rol(usuario):
    if usuario.rol not in INICIO_POR_ROL:
        raise PermissionDenied


def _guias_de(usuario):
    """Las guías que puede ver, en el orden del menú y con «Primeros pasos» de primera."""
    return [GUIAS[PRIMEROS_PASOS]] + [GUIAS[e.vista] for _, entradas in menu_para(usuario) for e in entradas]


@login_required
def indice(request):
    _exigir_rol(request.user)
    grupos = [(entradas[0].miga, [GUIAS[e.vista] for e in entradas]) for _, entradas in menu_para(request.user)]
    q = " ".join(request.GET.get("q", "").split())[:LARGO_MAXIMO]
    return render(request, "ayuda/indice.html", {
        "primeros": GUIAS[PRIMEROS_PASOS],
        "grupos": grupos,
        "q": q,
        "buscando": bool(palabras_de(q)),  # con «cómo» o una letra todavía no: siguen las guías
        # Se busca en las guías ya filtradas: nadie encuentra lo que su rol no puede hacer.
        "resultados": buscar(q, [g.para(request.user) for g in _guias_de(request.user)])
    })


@login_required
def guia(request, slug):
    _exigir_rol(request.user)
    elegida = next((g for g in GUIAS.values() if g.slug == slug), None)
    if elegida is None:
        raise Http404
    if not elegida.visible_para(request.user):
        raise PermissionDenied
    guias = _guias_de(request.user)
    i = guias.index(elegida)
    return render(request, "ayuda/guia.html", {
        "guia": elegida.para(request.user),
        "anterior": guias[i - 1] if i else None,
        "siguiente": guias[i + 1] if i + 1 < len(guias) else None,
    })
