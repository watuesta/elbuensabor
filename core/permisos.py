"""Permisos por rol: la matriz en un solo lugar (tabla en el README).

De aquí salen el menú de cada rol y la validación en el servidor (`requiere_permiso`).
Para cambiar un permiso, se cambia solo `PERMISOS`.
"""

from dataclasses import dataclass
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from usuarios.models import Usuario

SA = Usuario.Rol.SUPER_ADMIN
AD = Usuario.Rol.ADMIN
GE = Usuario.Rol.GESTION
IN = Usuario.Rol.INFO

ADMINS = frozenset({SA, AD})
OPERACION = frozenset({SA, AD, GE})
TODOS = frozenset({SA, AD, GE, IN})

# vista -> acción -> roles que pueden hacerla. "ver" decide si la vista sale en el menú.
PERMISOS = {
    "resumen": {"ver": ADMINS},
    # Reportes por periodo (ver y descargar). Los de Finanzas, solo Admin y Super admin.
    "reportes": {"ver": OPERACION, "finanzas": ADMINS},
    "despachos": {
        "ver": OPERACION,
        "crear": OPERACION,
        "editar": OPERACION,
        "eliminar": OPERACION,
        "despachar": OPERACION,
    },
    # Info lo ve en la pantalla de la fábrica, pero no el detalle de cada despacho (porcentaje y
    # lo que se le paga al repartidor): ese botón exige despachos.ver.
    "en_reparto": {"ver": TODOS},
    "calendario": {
        "ver": TODOS,
        "crear": TODOS,
        "editar": OPERACION,
        "entregar": OPERACION,
        "cancelar": OPERACION,
        "eliminar": ADMINS,
        "ver_montos": OPERACION,  # Info no ve valores en dinero.
    },
    "entregas": {
        "ver": OPERACION,
        "recibir": OPERACION,  # devoluciones y cerrar la cuenta
        # Reabrir una entrega ya recibida, corregirla y volver a recibirla: nadie más la toca mientras tanto.
        "reabrir": frozenset({SA}),
        "anular_abono": OPERACION,  # una entrega parcial registrada por error
        "pagar_comision": OPERACION,  # la ganancia acumulada del repartidor se paga en Entregas
    },
    # Venta genérica de contado, por fuera de un despacho. Info no: mueve dinero y comisión.
    "ventas": {"ver": OPERACION, "crear": OPERACION, "anular": OPERACION},
    "creditos": {
        "ver": OPERACION,
        "crear": TODOS,  # desde En reparto, también Info (en Entregas además se exige recibir)
        "editar": OPERACION,  # solo antes de recibir la cuenta (se valida en operacion/entregas.py)
        "eliminar": OPERACION,
        "cobrar": OPERACION,  # el negocio cobró al cliente, antes o después de la entrega
    },
    "productos": {
        "ver": OPERACION,
        "buscar": TODOS,  # Info elige producto al programar un pedido (sin ver el costo).
        "crear": OPERACION,  # Gestión lo crea con su costo; corregirlo después es de Admin y Super admin
        "editar": ADMINS,
        "eliminar": ADMINS,
    },
    "empleados": {
        "ver": OPERACION,
        "buscar": TODOS,  # Info elige empleado al programar un pedido.
        "crear": OPERACION,
        "editar": OPERACION,
        "eliminar": ADMINS,  # TODO(decidir): ¿Gestión puede desactivar empleados?
        "cambiar_porcentaje": ADMINS,  # de un empleado ya creado; al crearlo, quien lo registra lo escribe
    },
    "clientes": {
        "ver": OPERACION,
        "buscar": TODOS,  # Info busca clientes al programar un pedido.
        "crear": OPERACION,
        "crear_rapido": TODOS,  # desde el buscador de los popups (Info registra créditos y pedidos)
        "editar": OPERACION,
        "eliminar": ADMINS,  # TODO(decidir): ¿Gestión puede desactivar clientes?
    },
    "compras": {"ver": ADMINS, "crear": ADMINS, "editar": ADMINS, "eliminar": ADMINS},
    "nomina": {"ver": ADMINS, "crear": ADMINS, "editar": ADMINS, "eliminar": ADMINS},
    "gastos": {"ver": ADMINS, "crear": ADMINS, "editar": ADMINS, "eliminar": ADMINS},
    "proveedores": {"ver": ADMINS, "buscar": ADMINS, "crear": ADMINS, "editar": ADMINS, "eliminar": ADMINS},
    # Aportes, retiros, inversiones, ahorros y préstamos.
    "movimientos_caja": {"ver": ADMINS, "crear": ADMINS, "editar": ADMINS, "eliminar": ADMINS, "cerrar": ADMINS},
    "usuarios": {
        "ver": ADMINS,
        "crear": frozenset({SA}),
        "editar": frozenset({SA}),
        "desactivar": frozenset({SA}),
    },
}


def puede(usuario, vista, accion="ver"):
    if not getattr(usuario, "is_authenticated", False) or not usuario.is_active:
        return False
    try:
        roles = PERMISOS[vista][accion]
    except KeyError:
        raise KeyError(f"Permiso no definido: {vista}.{accion}") from None
    return usuario.rol in roles


def requiere_permiso(vista, accion="ver"):
    """Decorador de vistas: exige sesión y permiso; si no lo tiene, 403 "Sin permiso"."""
    PERMISOS[vista][accion]  # Falla al importar si el permiso no existe.

    def decorador(funcion):
        @wraps(funcion)
        @login_required
        def envoltura(request, *args, **kwargs):
            if not puede(request.user, vista, accion):
                raise PermissionDenied
            request.vista_actual = vista
            return funcion(request, *args, **kwargs)

        return envoltura

    return decorador


@dataclass(frozen=True)
class EntradaMenu:
    vista: str
    etiqueta: str
    url_name: str
    grupo: str
    miga: str = ""  # Texto de la miga de pan; por defecto, el nombre del grupo.


# Orden del menú. Cada fase cambia `url_name` cuando
# la vista real reemplaza a la de "en construcción".
MENU = [
    EntradaMenu("resumen", "Resumen del negocio", "resumen", "INICIO", "Inicio"),
    EntradaMenu("reportes", "Reportes", "reportes", "INICIO", "Inicio"),
    EntradaMenu("despachos", "Despachos", "despachos", "OPERACIÓN", "Operación"),
    EntradaMenu("en_reparto", "En reparto", "en_reparto", "OPERACIÓN", "Operación"),
    EntradaMenu("calendario", "Calendario de pedidos", "calendario", "OPERACIÓN", "Operación"),
    EntradaMenu("entregas", "Entregas", "entregas", "OPERACIÓN", "Operación"),
    EntradaMenu("ventas", "Ventas", "ventas", "OPERACIÓN", "Operación"),
    EntradaMenu("productos", "Productos", "productos", "GESTIÓN", "Gestión"),
    EntradaMenu("empleados", "Empleados", "empleados", "GESTIÓN", "Gestión"),
    EntradaMenu("clientes", "Clientes", "clientes", "GESTIÓN", "Gestión"),
    EntradaMenu("compras", "Compras", "compras", "FINANZAS", "Finanzas"),
    EntradaMenu("nomina", "Nómina", "nomina", "FINANZAS", "Finanzas"),
    EntradaMenu("gastos", "Gastos", "gastos", "FINANZAS", "Finanzas"),
    EntradaMenu("proveedores", "Proveedores", "proveedores", "FINANZAS", "Finanzas"),
    EntradaMenu("movimientos_caja", "Movimientos de caja", "movimientos_caja", "FINANZAS", "Finanzas"),
    EntradaMenu("usuarios", "Usuarios", "usuarios", "SISTEMA", "Sistema"),
]
MENU_POR_VISTA = {entrada.vista: entrada for entrada in MENU}

# Grupos del menú que se pueden plegar para ahorrar espacio. Inicio y Sistema quedan siempre a la vista.
GRUPOS_PLEGABLES = frozenset({"OPERACIÓN", "GESTIÓN", "FINANZAS"})

# Pantalla de inicio de cada rol.
INICIO_POR_ROL = {SA: "resumen", AD: "resumen", GE: "despachos", IN: "calendario"}


def menu_para(usuario):
    """Grupos del menú visibles para el usuario: [(grupo, [EntradaMenu, ...]), ...]."""
    grupos = []
    for entrada in MENU:
        if not puede(usuario, entrada.vista):
            continue
        if grupos and grupos[-1][0] == entrada.grupo:
            grupos[-1][1].append(entrada)
        else:
            grupos.append((entrada.grupo, [entrada]))
    return grupos
