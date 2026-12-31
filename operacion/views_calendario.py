"""Calendario de pedidos (mockups 04 y 05): calendario mensual, lista de pedidos y popups."""

import calendar
from urllib.parse import parse_qsl, urlsplit, urlunsplit
from datetime import date

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.festivos import festivos_entre
from core.paginacion import paginar
from core.permisos import puede, requiere_permiso
from personas.forms import ClienteForm
from personas.models import Cliente, Empleado

from . import servicios
from .forms import PedidoForm
from .models import Pedido
from .views import es_htmx, leer_fecha, mensajes_de, pk_o_none, render_popup, volver_seguro

PEDIDOS_POR_PAGINA = 10
ESTADOS_FILTRO = {"activos": Pedido.Estado.ACTIVO, "asignados": Pedido.Estado.ENTREGADO, "cancelados": Pedido.Estado.CANCELADO}


def leer_mes(texto):
    hoy = timezone.localdate()
    try:
        anio, mes = (int(p) for p in (texto or "").split("-"))
        if not 2000 <= anio <= 2100:
            raise ValueError
        return date(anio, mes, 1)
    except (TypeError, ValueError):
        return hoy.replace(day=1)


def mover_mes(primero, pasos):
    indice = primero.year * 12 + primero.month - 1 + pasos
    return date(indice // 12, indice % 12 + 1, 1)


CHIPS_POR_DIA = 3  # filas que caben en una casilla sin agrandarla (el festivo ocupa una)


def chips_del_dia(pedidos, festivo):
    """(pedidos que se ven, cuántos quedan en «+N más»). Si no caben todos, el último lugar es el «+N más»."""
    cupo = CHIPS_POR_DIA - (1 if festivo else 0)
    if len(pedidos) <= cupo:
        return pedidos, 0
    return pedidos[: cupo - 1], len(pedidos) - (cupo - 1)


def semanas_del_mes(primero, pedidos):
    """Semanas de lunes a domingo con sus días, festivos y pedidos (sin los cancelados)."""
    semanas = calendar.Calendar(firstweekday=0).monthdatescalendar(primero.year, primero.month)
    festivos = festivos_entre(semanas[0][0], semanas[-1][-1])
    por_dia = {}
    for pedido in pedidos:
        por_dia.setdefault(pedido.fecha_entrega, []).append(pedido)
    hoy = timezone.localdate()
    filas = []
    for semana in semanas:
        fila = []
        for dia in semana:
            del_dia = por_dia.get(dia, [])
            visibles, mas = chips_del_dia(del_dia, festivos.get(dia))
            fila.append({
                "fecha": dia,
                "otro_mes": dia.month != primero.month,
                "es_hoy": dia == hoy,
                "festivo": festivos.get(dia),
                "pedidos": del_dia,
                "visibles": visibles,
                "mas": mas,
            })
        filas.append(fila)
    return filas


def url_calendario(request):
    return volver_seguro(request, request.GET.get("volver") or request.POST.get("volver"), reverse("calendario"))


@requiere_permiso("calendario")
def calendario_vista(request):
    primero = leer_mes(request.GET.get("mes"))
    semanas_qs = calendar.Calendar(firstweekday=0).monthdatescalendar(primero.year, primero.month)
    desde, hasta = semanas_qs[0][0], semanas_qs[-1][-1]
    base = Pedido.objects.select_related("producto", "cliente", "empleado", "item_despacho__despacho", "creado_por")
    # Lo cancelado no se ve en la cuadrícula: solo en la lista, con su filtro.
    del_calendario = list(base.filter(fecha_entrega__range=(desde, hasta)).exclude(estado=Pedido.Estado.CANCELADO))

    pestana = "asignados" if request.GET.get("vista") == "asignados" else "calendario"
    # Abre en «Activos»; «Todos» solo si se pide.
    estado = request.GET.get("estado")
    if estado != "todos" and estado not in ESTADOS_FILTRO:
        estado = "activos"
    empleado = Empleado.objects.filter(pk=pk_o_none(request.GET.get("empleado"))).first()
    cliente = Cliente.objects.filter(pk=pk_o_none(request.GET.get("cliente"))).first()

    del_mes = base.filter(fecha_entrega__year=primero.year, fecha_entrega__month=primero.month)
    if empleado:
        del_mes = del_mes.filter(empleado=empleado)
    if cliente:
        del_mes = del_mes.filter(cliente=cliente)
    conteos = del_mes.aggregate(
        todos=Count("pk", filter=~Q(estado=Pedido.Estado.CANCELADO)),
        activos=Count("pk", filter=Q(estado=Pedido.Estado.ACTIVO)),
        asignados=Count("pk", filter=Q(estado=Pedido.Estado.ENTREGADO)),
        cancelados=Count("pk", filter=Q(estado=Pedido.Estado.CANCELADO)),
    )
    # «Todos» son los vigentes (activos y asignados); los cancelados solo salen en su filtro.
    if estado in ESTADOS_FILTRO:
        lista = del_mes.filter(estado=ESTADOS_FILTRO[estado])
    else:
        lista = del_mes.exclude(estado=Pedido.Estado.CANCELADO)
    # Lo más reciente arriba: la lista se acumula durante el mes.
    lista = lista.order_by("-fecha_entrega", "-hora_entrega", "-pk")
    pagina, rango_paginas = paginar(lista, request.GET.get("pagina"), PEDIDOS_POR_PAGINA)
    # Lo que se conserva al cambiar de página.
    filtros = {"mes": f"{primero:%Y-%m}", "estado": estado}
    if empleado:
        filtros["empleado"] = empleado.pk
    if cliente:
        filtros["cliente"] = cliente.pk
    # «Asignados»: solo los pedidos que vinieron del calendario y ya se le asignaron al repartidor.
    despachados = base.filter(estado=Pedido.Estado.ENTREGADO).order_by("-entregado_en")[:50]

    # Los festivos de los días que se ven en la cuadrícula (incluye el 1 ene si aparece en diciembre).
    festivos_mes = festivos_entre(desde, hasta)
    return render_pagina(
        request,
        {
            "primero": primero,
            "hoy": timezone.localdate(),
            "anterior": mover_mes(primero, -1),
            "siguiente": mover_mes(primero, 1),
            "semanas": semanas_del_mes(primero, del_calendario),
            "festivos_mes": festivos_mes,
            "pestana": pestana,
            "estado": estado,
            "empleado": empleado,
            "cliente": cliente,
            "pedidos": pagina.object_list,
            "pagina": pagina,
            "rango_paginas": rango_paginas,
            "consulta_qs": urlencode(filtros),
            "conteos": conteos,
            "despachados": despachados,
            "total_despachados": Pedido.objects.filter(estado=Pedido.Estado.ENTREGADO).count(),
            **permisos_calendario(request.user),
        },
    )


def render_pagina(request, contexto):
    contexto["volver"] = request.get_full_path()
    return render(request, "operacion/calendario.html", contexto)


def permisos_calendario(usuario):
    return {
        "ver_montos": puede(usuario, "calendario", "ver_montos"),
        "puede_crear": puede(usuario, "calendario", "crear"),
        "puede_editar": puede(usuario, "calendario", "editar"),
        "puede_entregar": puede(usuario, "calendario", "entregar"),
        "puede_cancelar": puede(usuario, "calendario", "cancelar"),
        "puede_crear_cliente": puede(usuario, "clientes", "crear_rapido"),
        "form_direccion": ClienteForm(),  # «Agregar dirección» al crear el cliente desde el buscador
    }


def _respuesta_guardado(request, volver):
    if es_htmx(request):
        respuesta = HttpResponse()
        respuesta["HX-Redirect"] = volver
        return respuesta
    return redirect(volver)


def sin_pagina(url):
    """La misma URL sin ?pagina=: un pedido nuevo puede caer en otra página de la lista."""
    partes = urlsplit(url)
    consulta = [(k, v) for k, v in parse_qsl(partes.query, keep_blank_values=True) if k != "pagina"]
    return urlunsplit(partes._replace(query=urlencode(consulta)))


def formulario_pedido(request, pedido=None):
    volver = url_calendario(request)
    if pedido is None:
        volver = sin_pagina(volver)
    inicial = {}
    if pedido is None:
        # Doble clic en un día del calendario: el pedido llega con esa fecha (si no es pasada).
        fecha = leer_fecha(request.GET.get("fecha")) if request.GET.get("fecha") else None
        if fecha and fecha >= timezone.localdate():
            inicial["fecha_entrega"] = fecha
    form = PedidoForm(request.POST or None, instance=pedido, initial=inicial)
    if request.method == "POST" and form.is_valid():
        guardado = guardar_pedido(form, pedido, request.user)
        messages.success(request, f"Pedido {guardado.codigo} {'guardado' if pedido else 'programado'} para el {guardado.fecha_entrega:%d/%m/%Y}.")
        return _respuesta_guardado(request, volver)
    elegido = {
        campo: form.cleaned_data.get(campo) if form.is_bound and hasattr(form, "cleaned_data") else getattr(pedido, campo, None)
        for campo in ("producto", "cliente", "empleado")
    }
    contexto = {
        "form": form,
        "pedido": pedido,
        "producto_sel": elegido["producto"],
        "cliente_sel": elegido["cliente"],
        "empleado_sel": elegido["empleado"],
        # Si escribió un nombre sin elegirlo, vuelve a verlo junto al error.
        "empleado_texto": elegido["empleado"].nombre_completo if elegido["empleado"] else request.POST.get("empleado_texto", ""),
        "volver": volver,
        # «Asignar repartidor» (popup de un pedido sin repartidor) abre la edición en ese campo.
        "enfocar_empleado": request.GET.get("enfocar") == "empleado" or bool(form.is_bound and form.errors.get("empleado")),
        **permisos_calendario(request.user),
    }
    return render_popup(request, "operacion/programar_pedido.html", contexto)


@transaction.atomic
def guardar_pedido(form, pedido, usuario):
    """Crea o edita. Al editar se bloquea y se revisa que siga ACTIVO, y solo se guardan los campos
    del formulario: así no se deshace una entrega o cancelación que pasó al mismo tiempo."""
    if pedido is None:
        form.instance.registrar_autor(usuario)
        return form.save()
    actual = Pedido.objects.select_for_update().get(pk=pedido.pk)
    if not actual.activo:
        raise PermissionDenied
    nuevo = form.save(commit=False)
    nuevo.registrar_autor(usuario)
    nuevo.save(update_fields=PedidoForm.CAMPOS_EDITABLES + ["actualizado_por", "actualizado_en"])
    return nuevo


@requiere_permiso("calendario", "crear")
def programar_pedido(request):
    return formulario_pedido(request)


@requiere_permiso("calendario", "editar")
def editar_pedido(request, pk):
    pedido = get_object_or_404(Pedido.objects.select_related("producto", "cliente", "empleado"), pk=pk)
    if not pedido.activo:
        raise PermissionDenied
    return formulario_pedido(request, pedido)


@requiere_permiso("calendario")
def pedidos_del_dia(request, fecha):
    """Popup «+N más»: todos los pedidos de un día (sin los cancelados)."""
    dia = leer_fecha(fecha, None)
    if dia is None or dia.isoformat() != fecha:
        raise Http404
    pedidos = (
        Pedido.objects.filter(fecha_entrega=dia).exclude(estado=Pedido.Estado.CANCELADO)
        .select_related("producto", "cliente", "empleado")
        .order_by("hora_entrega", "pk")
    )
    contexto = {
        "dia": dia,
        "pedidos": pedidos,
        "festivo": festivos_entre(dia, dia).get(dia),
        "programable": dia >= timezone.localdate(),
        "volver": url_calendario(request),
        **permisos_calendario(request.user),
    }
    return render_popup(request, "operacion/pedidos_dia.html", contexto)


@requiere_permiso("calendario")
def ver_pedido(request, pk):
    pedido = get_object_or_404(
        Pedido.objects.select_related("producto", "cliente", "empleado", "entregado_por", "creado_por", "item_despacho__despacho"),
        pk=pk,
    )
    contexto = {"pedido": pedido, "volver": url_calendario(request), **permisos_calendario(request.user)}
    contexto["puede_ver_despacho"] = puede(request.user, "despachos", "ver")
    return render_popup(request, "operacion/ver_pedido.html", contexto)


@require_POST
@requiere_permiso("calendario", "entregar")
def entregar_pedido(request, pk):
    pedido = get_object_or_404(Pedido.objects.select_related("producto", "cliente"), pk=pk)
    volver = url_calendario(request)
    # Solo llega desde el popup «cuenta recibida»: el día que el usuario aceptó.
    dia = leer_fecha(request.POST.get("dia"), None)
    try:
        item = servicios.entregar_al_empleado(pedido, request.user, dia)
        fecha = item.despacho.fecha
        cuando = "de hoy" if fecha == timezone.localdate() else f"del {date_format(fecha, r'l j \d\e F')}"
        messages.success(
            request, f"Pedido {pedido.codigo} asignado: se sumó a las cuentas {cuando} de {item.despacho.empleado}."
        )
    except servicios.CuentaDeHoyRecibida as aviso:
        # El pedido trae el repartidor bloqueado dentro del servicio: se vuelve a leer para el popup.
        pedido = Pedido.objects.select_related("producto", "cliente", "empleado").get(pk=pedido.pk)
        contexto = {"pedido": pedido, "dia": aviso.dia, "volver": volver, **permisos_calendario(request.user)}
        return render_popup(request, "operacion/pedido_cuenta_recibida.html", contexto)
    except servicios.PedidoSinRepartidor:
        contexto = {"pedido": pedido, "volver": volver, **permisos_calendario(request.user)}
        return render_popup(request, "operacion/pedido_sin_repartidor.html", contexto)
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    return _respuesta_guardado(request, volver)


@require_POST
@requiere_permiso("calendario", "cancelar")
def cancelar_pedido(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk)
    try:
        servicios.cancelar_pedido(pedido, request.user)
        messages.success(request, f"Pedido {pedido.codigo} cancelado.")
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    return redirect(url_calendario(request))
