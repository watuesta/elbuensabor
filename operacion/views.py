from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from catalogo.models import Producto
from core.formato import formato_cop
from core.permisos import puede, requiere_permiso
from personas.models import Empleado

from . import servicios
from .calculos import comision
from .models import Credito, Despacho, DespachoItem


def es_htmx(request):
    return request.headers.get("HX-Request") == "true"


def pk_o_none(valor):
    """Id numérico o None: un valor raro en la URL no debe romper la página."""
    valor = str(valor or "").strip()
    return int(valor) if valor.isascii() and valor.isdigit() else None  # «²» o «٣» pasan isdigit() pero no int()


def volver_seguro(request, valor, defecto):
    """Adónde regresar después de un popup: solo rutas de esta misma app."""
    if valor and valor.startswith("/") and url_has_allowed_host_and_scheme(
        valor, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return valor
    return defecto


def leer_fecha(texto, defecto=None):
    """Fecha de la URL o del formulario; fuera de 2000–2100 (o inválida), el defecto.

    El rango evita errores al moverse al día anterior o siguiente desde fechas extremas.
    """
    try:
        fecha = date.fromisoformat(texto)
        if 2000 <= fecha.year <= 2100:
            return fecha
    except (TypeError, ValueError):
        pass
    return defecto or timezone.localdate()


def navegacion_dia(fecha, **conservar):
    """Contexto de componentes/navegador_dia.html: días vecinos y filtros que se conservan al moverse."""
    campos = [(nombre, valor) for nombre, valor in conservar.items() if valor not in (None, "")]
    return {
        "fecha": fecha,
        "hoy": timezone.localdate(),
        "anterior": fecha - timedelta(days=1),
        "siguiente": fecha + timedelta(days=1),
        "extra": urlencode(campos),
        "extra_campos": campos,
    }


def url_despachos(empleado_id=None, fecha=None):
    parametros = {}
    if empleado_id:
        parametros["empleado"] = empleado_id
    if fecha and fecha != timezone.localdate():
        parametros["fecha"] = fecha.isoformat()
    url = reverse("despachos")
    return f"{url}?{urlencode(parametros)}" if parametros else url


def mensajes_de(error):
    return error.messages if hasattr(error, "messages") else [str(error)]


def resumen(despacho, empleado):
    """Totales que muestran Despachos y los popups (calculados en el servidor)."""
    items = list(despacho.items.all()) if despacho else []
    total = sum(i.total for i in items)
    return {
        "items": items,
        "n_items": len(items),
        "unidades": sum(i.cantidad for i in items),
        "total": total,
        "porcentaje": empleado.porcentaje_ganancia,
        "a_pagar": comision(total, empleado.porcentaje_ganancia),
    }


def items_con_producto():
    return Prefetch("items", queryset=DespachoItem.objects.select_related("producto", "creado_por"))


# ───────── Despachos ─────────


@requiere_permiso("despachos")
def despachos(request):
    fecha = leer_fecha(request.GET.get("fecha"))
    empleado = Empleado.objects.filter(pk=pk_o_none(request.GET.get("empleado"))).first()
    despacho = None
    if empleado:
        despacho = (
            Despacho.objects.filter(empleado=empleado, fecha=fecha)
            .select_related("despachado_por", "cuenta__recepcion")
            .prefetch_related(items_con_producto())
            .first()
        )
    contexto = {
        "fecha": fecha,
        "es_hoy": fecha == timezone.localdate(),
        "empleado": empleado,
        "despacho": despacho,
        "frecuentes": servicios.productos_frecuentes(),
        "volver": url_despachos(empleado.pk if empleado else None, fecha),
    }
    if empleado:
        contexto.update(resumen(despacho, empleado))
    return render(request, "operacion/despachos.html", contexto)


@require_POST
@requiere_permiso("despachos", "crear")
def agregar_item(request):
    empleado = get_object_or_404(Empleado, pk=pk_o_none(request.POST.get("empleado")), activo=True)
    fecha = leer_fecha(request.POST.get("fecha"))
    try:
        # Los chips de «Frecuentes» envían su producto en otro campo para no chocar con el buscador.
        producto_id = pk_o_none(request.POST.get("producto_frecuente") or request.POST.get("producto"))
        producto = Producto.objects.filter(pk=producto_id, activo=True).first()
        if producto is None:
            raise ValidationError("Elige un producto de la lista.")
        cantidad = servicios.leer_cantidad(request.POST.get("cantidad", ""))
        item = servicios.agregar_item(empleado, fecha, producto, cantidad, request.user)
        messages.success(request, f"Agregado: {item.producto} × {item.cantidad.normalize():f} {producto.unidad_corta}.")
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    return redirect(url_despachos(empleado.pk, fecha))


@require_POST
@requiere_permiso("despachos", "editar")
def cambiar_cantidad(request, pk):
    item = get_object_or_404(DespachoItem.objects.select_related("despacho"), pk=pk)
    try:
        servicios.cambiar_cantidad(item, servicios.leer_cantidad(request.POST.get("cantidad", "")), request.user)
        messages.success(request, f"Cantidad guardada: {item.producto}.")
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    return redirect(url_despachos(item.despacho.empleado_id, item.despacho.fecha))


@require_POST
@requiere_permiso("despachos", "eliminar")
def quitar_item(request, pk):
    item = get_object_or_404(DespachoItem.objects.select_related("despacho", "producto"), pk=pk)
    despacho = item.despacho
    try:
        servicios.quitar_item(item, request.user)
        messages.success(request, f"Quitado: {item.producto}.")
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    return redirect(url_despachos(despacho.empleado_id, despacho.fecha))


@require_POST
@requiere_permiso("despachos", "despachar")
def despachar(request, pk):
    despacho = get_object_or_404(Despacho, pk=pk)
    try:
        servicios.despachar(despacho, request.user)
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
        return redirect(url_despachos(despacho.empleado_id, despacho.fecha))
    # Despachado: la vista queda limpia para el siguiente; el despacho ya se ve en En reparto.
    messages.success(
        request,
        f"Despacho de {despacho.empleado} creado por {formato_cop(despacho.total)}. "
        "Ya salió a reparto: lo ves en «En reparto», donde también puedes agregarle créditos.",
    )
    destino = url_despachos(None, despacho.fecha)
    if es_htmx(request):
        # Recarga completa: también el filtro de fecha (fuera de #trabajo) queda sin el empleado.
        respuesta = HttpResponse()
        respuesta["HX-Redirect"] = destino
        return respuesta
    return redirect(destino)


# ───────── Popups: ver y editar despacho ─────────


def render_popup(request, plantilla, contexto, status=200):
    """Con HTMX devuelve solo el popup; sin JavaScript, una página con el mismo contenido."""
    contexto["base_popup"] = "componentes/modal.html" if es_htmx(request) else "componentes/modal_pagina.html"
    return render(request, plantilla, contexto, status=status)


@requiere_permiso("despachos")
def ver_despacho(request, pk):
    despacho = get_object_or_404(
        Despacho.objects.select_related("empleado", "despachado_por", "cuenta__recepcion").prefetch_related(items_con_producto()),
        pk=pk,
    )
    contexto = {
        "despacho": despacho,
        "volver": volver_seguro(request, request.GET.get("volver"), url_despachos(despacho.empleado_id, despacho.fecha)),
    }
    contexto.update(resumen(despacho, despacho.empleado))
    return render_popup(request, "operacion/ver_despacho.html", contexto)


@requiere_permiso("despachos", "editar")
def editar_despacho(request, pk):
    despacho = get_object_or_404(
        Despacho.objects.select_related("empleado").prefetch_related(items_con_producto()), pk=pk
    )
    volver = volver_seguro(
        request,
        request.POST.get("volver") or request.GET.get("volver"),
        url_despachos(despacho.empleado_id, despacho.fecha),
    )
    errores = []
    if request.method == "POST":
        try:
            empleado = Empleado.objects.filter(pk=pk_o_none(request.POST.get("empleado"))).first()
            if empleado is None:
                raise ValidationError("Elige un empleado de la lista.")
            fecha = leer_fecha(request.POST.get("fecha"), despacho.fecha)
            filas = leer_filas(request.POST)
            despacho = servicios.editar_despacho(
                despacho, empleado, fecha, filas, request.POST.get("motivo", ""), request.user
            )
            messages.success(request, "Despacho guardado.")
            if es_htmx(request):
                respuesta = HttpResponse()
                respuesta["HX-Redirect"] = volver
                return respuesta
            return redirect(volver)
        except ValidationError as error:
            errores = mensajes_de(error)

    if errores:
        # Se vuelve a mostrar lo que el usuario escribió, no lo guardado.
        filas_js = filas_desde_post(request.POST, despacho)
        empleado_sel = Empleado.objects.filter(pk=pk_o_none(request.POST.get("empleado"))).first()
        fecha_sel = request.POST.get("fecha") or despacho.fecha.isoformat()
    else:
        filas_js = [fila_js(item.pk, item.producto, item.cantidad, item) for item in despacho.items.all()]
        empleado_sel = despacho.empleado
        fecha_sel = despacho.fecha.isoformat()
    contexto = {
        "despacho": despacho,
        "filas_js": filas_js,
        "errores": errores,
        "motivo": request.POST.get("motivo", ""),
        "empleado_sel": empleado_sel,
        "fecha_sel": fecha_sel,
        "largo_motivo": servicios.LARGO_MOTIVO,
        "volver": volver,
    }
    contexto.update(resumen(despacho, despacho.empleado))
    # 200 también con errores: htmx no reemplaza el contenido de respuestas 4xx.
    return render_popup(request, "operacion/editar_despacho.html", contexto)


def fila_js(item_id, producto, cantidad, item=None):
    """Una fila del popup «Editar despacho» para Alpine."""
    return {
        "item": item_id,
        "producto": producto.pk if producto else "",
        "texto": producto.nombre if producto else "",
        "unidad": producto.unidad_corta if producto else "",
        "costo": producto.costo_unitario if producto else None,
        "precio": item.precio_unitario if item else None,
        "productoOriginal": item.producto_id if item else None,
        "cantidad": f"{cantidad.normalize():f}" if hasattr(cantidad, "normalize") else str(cantidad),
        # Línea de un pedido del calendario ya entregado: se muestra pero no se cambia.
        "bloqueada": bool(item and item.pedido_id),
        "pedido": item.pedido_id if item else None,
    }


def filas_desde_post(datos, despacho):
    actuales = {item.pk: item for item in despacho.items.all()}
    productos = Producto.objects.in_bulk([p for p in datos.getlist("producto") if p.isdigit()])
    filas = []
    for item_id, producto_id, cantidad in zip(datos.getlist("item"), datos.getlist("producto"), datos.getlist("cantidad")):
        item = actuales.get(pk_o_none(item_id))
        producto = productos.get(pk_o_none(producto_id))
        filas.append(fila_js(item.pk if item else None, producto, cantidad, item))
    return filas


def leer_filas(datos):
    ids, productos, cantidades = datos.getlist("item"), datos.getlist("producto"), datos.getlist("cantidad")
    if not (len(ids) == len(productos) == len(cantidades)):
        raise ValidationError("El formulario llegó incompleto. Recarga la página e intenta de nuevo.")
    por_id = Producto.objects.in_bulk([p for p in productos if p.isdigit()])
    filas = []
    for item_id, producto_id, cantidad in zip(ids, productos, cantidades):
        producto = por_id.get(int(producto_id)) if producto_id.isdigit() else None
        if producto is None:
            raise ValidationError("Elige un producto en cada fila.")
        filas.append((int(item_id) if item_id.isdigit() else None, producto, servicios.leer_cantidad(cantidad)))
    return filas


# ───────── En reparto ─────────


@requiere_permiso("en_reparto")
def en_reparto(request):
    fecha = leer_fecha(request.GET.get("fecha"))
    despachos_qs = (
        Despacho.objects.filter(fecha=fecha, estado=Despacho.Estado.EN_REPARTO)
        .select_related("empleado", "despachado_por", "cuenta__recepcion")
        .prefetch_related(
            items_con_producto(),
            Prefetch(
                "cuenta__creditos",
                queryset=Credito.objects.select_related("cliente", "pagado_por").prefetch_related("items__item__producto").order_by("pk"),
            ),
        )
        .order_by("empleado__primer_nombre", "empleado__primer_apellido")
    )
    empleado = Empleado.objects.filter(pk=pk_o_none(request.GET.get("empleado"))).first()
    if empleado:
        despachos_qs = despachos_qs.filter(empleado=empleado)
    lista = list(despachos_qs)
    for despacho in lista:
        # Créditos registrados antes de la entrega (los mismos del paso 2 de Entregas).
        cuenta = getattr(despacho, "cuenta", None)
        despacho.creditos = list(cuenta.creditos.all()) if cuenta else []
        despacho.total_creditos = sum(c.valor for c in despacho.creditos)
        despacho.total_cobrados = sum(c.valor for c in despacho.creditos if c.pagado)
    return render(
        request,
        "operacion/en_reparto.html",
        {
            **navegacion_dia(fecha, empleado=empleado.pk if empleado else None),
            "es_hoy": fecha == timezone.localdate(),
            "empleado": empleado,
            "despachos": lista,
            "total_dia": sum(d.total for d in lista),
            "puede_editar": puede(request.user, "despachos", "editar"),
            "puede_ver_detalle": puede(request.user, "despachos", "ver"),
            "puede_agregar_credito": puede(request.user, "creditos", "crear"),
            "puede_editar_credito": puede(request.user, "creditos", "editar"),
            "puede_quitar_credito": puede(request.user, "creditos", "eliminar"),
            "puede_cobrar": puede(request.user, "creditos", "cobrar"),
        },
    )
