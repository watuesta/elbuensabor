from .permisos import GRUPOS_PLEGABLES, MENU_POR_VISTA, menu_para


def navegacion(request):
    # Refresco automático de una vista en vivo: no debe consumir los mensajes pendientes
    # («Guardado», «Cancelado»…), que son para la próxima página que la persona abra.
    contexto = {"en_vivo": request.headers.get("X-En-Vivo") == "1"}
    usuario = getattr(request, "user", None)
    if usuario is None or not usuario.is_authenticated:
        return contexto
    vista = getattr(request, "vista_actual", None)
    return {
        **contexto,
        "menu": menu_para(usuario),
        "vista_actual": vista,
        "entrada_actual": MENU_POR_VISTA.get(vista),
        "grupos_plegables": GRUPOS_PLEGABLES,
    }
