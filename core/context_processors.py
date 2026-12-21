from .permisos import GRUPOS_PLEGABLES, MENU_POR_VISTA, menu_para


def navegacion(request):
    usuario = getattr(request, "user", None)
    if usuario is None or not usuario.is_authenticated:
        return {}
    vista = getattr(request, "vista_actual", None)
    return {
        "menu": menu_para(usuario),
        "vista_actual": vista,
        "entrada_actual": MENU_POR_VISTA.get(vista),
        "grupos_plegables": GRUPOS_PLEGABLES,
    }
