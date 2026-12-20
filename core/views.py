from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .permisos import INICIO_POR_ROL, MENU_POR_VISTA, requiere_permiso


@login_required
def inicio(request):
    """Lleva a cada rol a su pantalla de inicio."""
    vista = INICIO_POR_ROL.get(request.user.rol)
    if vista is None:
        return render(request, "core/sin_rol.html", status=403)
    return redirect(MENU_POR_VISTA[vista].url_name)


def en_construccion(vista):
    """Vista temporal para las secciones que llegan en fases siguientes."""

    @requiere_permiso(vista)
    def _vista(request):
        return render(request, "core/en_construccion.html", {"entrada": MENU_POR_VISTA[vista]})

    _vista.__name__ = f"en_construccion_{vista}"
    return _vista
