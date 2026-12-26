"""Créditos desde En reparto: registrarlos antes de la entrega, editarlos, quitarlos y cobrarlos.

Son los mismos créditos del paso 2 de Entregas (misma cuenta del día y mismas reglas en
operacion/entregas.py): lo que se registra aquí aparece allá al recibir la cuenta.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.formato import formato_cop
from core.permisos import puede, requiere_permiso
from personas.models import Cliente

from . import entregas as servicio, servicios
from .forms import CobroCreditoForm, CreditoRepartoForm
from .models import Credito, CuentaDia, Despacho
from .views import es_htmx, mensajes_de, render_popup, volver_seguro


def _volver(request, cuenta):
    defecto = f"{reverse('en_reparto')}?fecha={cuenta.fecha.isoformat()}"
    return volver_seguro(request, request.POST.get("volver") or request.GET.get("volver"), defecto)


def _ir(request, destino):
    if es_htmx(request):
        respuesta = HttpResponse()
        respuesta["HX-Redirect"] = destino
        return respuesta
    return redirect(destino)


def leer_lineas(datos, modo, disponibles):
    """{item_id: cantidad} según el modo: todo lo disponible, lo elegido por producto, o None (monto)."""
    if modo == CreditoRepartoForm.MONTO:
        return None
    if modo == CreditoRepartoForm.TODO:
        lineas = {item.pk: cantidad for item, cantidad in disponibles if cantidad > 0}
        if not lineas:
            raise ValidationError("No queda nada de este despacho por dejar en crédito: escribe un valor específico.")
        return lineas
    lineas = {}
    for item, _ in disponibles:
        texto = datos.get(f"cantidad_{item.pk}", "").strip()
        if texto in ("", "0"):
            continue
        try:
            lineas[item.pk] = servicios.leer_cantidad(texto)
        except ValidationError as error:
            raise ValidationError(f"{item.producto}: {error.messages[0]}") from None
    return lineas


def lineas_js(disponibles, credito=None, datos=None):
    """Productos del despacho para el popup (Alpine), con lo disponible y lo ya elegido."""
    elegidos = {linea.item_id: linea.cantidad for linea in credito.items.all()} if credito else {}
    filas = []
    for item, disponible in disponibles:
        if datos is not None:
            cantidad = datos.get(f"cantidad_{item.pk}", "")
        else:
            cantidad = servicio._cant(elegidos[item.pk]) if item.pk in elegidos else ""
        filas.append(
            {
                "id": item.pk,
                "nombre": item.producto.nombre,
                "unidad": item.producto.unidad_corta,
                "precio": item.precio_unitario,
                "disponible": servicio._cant(disponible),
                "cantidad": cantidad,
            }
        )
    return filas


def devoluciones_de_entregas(request):
    """Devoluciones escritas en el paso 1 de Entregas que viajan con el popup (aún sin guardar).

    Solo cuentan para quien puede recibir cuentas; desde En reparto no llegan.
    -> ({item_id: cantidad}, [(campo, texto)] para reenviarlas ocultas al guardar)
    """
    datos = request.POST if request.method == "POST" else request.GET
    campos = [(clave, valor) for clave, valor in datos.items() if clave.startswith("devuelto_") and clave[9:].isdigit()]
    if not campos or not puede(request.user, "entregas", "recibir"):
        return {}, []
    try:
        return servicio.leer_devueltos(dict(campos)), campos
    except ValidationError:
        return {}, campos  # al guardar, guardar_devoluciones dice qué está mal


def _guardar_devueltos(request, cuenta, campos_devueltos):
    """Guarda las devoluciones que viajan con un cobro, para no perder lo escrito al recargar."""
    if campos_devueltos:
        servicio.guardar_devoluciones(cuenta, servicio.leer_devueltos(dict(campos_devueltos)), request.user)


def _popup_credito(request, cuenta, credito=None):
    usuario = request.user
    puede_cobrar = credito is None and puede(usuario, "creditos", "cobrar")
    form = CreditoRepartoForm(request.POST or None, credito=credito, puede_cobrar=puede_cobrar)
    volver = _volver(request, cuenta)
    devueltos, campos_devueltos = devoluciones_de_entregas(request)
    disponibles = servicio.disponibles(cuenta, sin_credito=credito.pk if credito else None, devueltos=devueltos)
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        try:
            with transaction.atomic():
                _guardar_credito(request, cuenta, credito, datos, disponibles, campos_devueltos)
            return _ir(request, volver)
        except ValidationError as error:
            for mensaje in mensajes_de(error):
                form.add_error(None, mensaje)
    if credito is not None and not form.is_bound:
        modo = CreditoRepartoForm.PRODUCTOS if credito.items.exists() else CreditoRepartoForm.MONTO
        form.initial.update({"cliente": credito.cliente_id, "valor": credito.valor, "detalle": credito.detalle, "modo": modo})
    cliente_id = form["cliente"].value()
    contexto = {
        "form": form,
        "cuenta": cuenta,
        "credito": credito,
        "cliente_sel": Cliente.objects.filter(pk=cliente_id).first() if str(cliente_id or "").isdigit() else None,
        "puede_cobrar": puede_cobrar,
        "puede_crear_cliente": puede(usuario, "clientes", "crear_rapido"),
        "medios": Credito.Medio.choices,
        "volver": volver,
        "modos": CreditoRepartoForm.MODOS,
        # Solo un modo conocido llega al x-data del popup (nunca el texto enviado tal cual).
        "modo": form["modo"].value() if form["modo"].value() in dict(CreditoRepartoForm.MODOS) else CreditoRepartoForm.PRODUCTOS,
        "lineas_js": lineas_js(disponibles, credito, request.POST if form.is_bound else None),
        "campos_devueltos": campos_devueltos,
    }
    # 200 también con errores: htmx no reemplaza el contenido de respuestas 4xx.
    return render_popup(request, "operacion/credito_reparto.html", contexto)


def _guardar_credito(request, cuenta, credito, datos, disponibles, campos_devueltos):
    """Guarda el crédito (y antes las devoluciones que vienen de Entregas, en la misma transacción)."""
    usuario = request.user
    if campos_devueltos:
        servicio.guardar_devoluciones(
            cuenta, servicio.leer_devueltos(dict(campos_devueltos)), usuario, sin_credito=credito.pk if credito else None
        )
        disponibles = servicio.disponibles(cuenta, sin_credito=credito.pk if credito else None)
    lineas = leer_lineas(request.POST, datos["modo"], disponibles)
    if credito is None:
        cobrado_con = datos.get("medio_pago", "") if datos.get("cobrado") else ""
        guardado = servicio.agregar_credito(
            cuenta, datos["cliente"], datos["valor"], cuenta.fecha, datos["detalle"], usuario, cobrado_con, lineas
        )
        texto = f"Crédito agregado: {guardado.cliente} · {formato_cop(guardado.valor)}"
        texto += " (ya cobrado por el negocio)." if cobrado_con else "."
    else:
        guardado = servicio.editar_credito(
            credito, datos["cliente"], datos["valor"], credito.fecha, datos["detalle"], usuario, lineas
        )
        texto = f"Crédito de {guardado.cliente} guardado."
    messages.success(request, texto)


@requiere_permiso("creditos", "crear")
def nuevo_credito(request, cuenta):
    cuenta = get_object_or_404(
        CuentaDia.objects.select_related("despacho__empleado"), pk=cuenta, despacho__estado=Despacho.Estado.EN_REPARTO
    )
    return _popup_credito(request, cuenta)


@requiere_permiso("creditos", "editar")
def editar_credito(request, pk):
    credito = get_object_or_404(Credito.objects.select_related("cliente", "cuenta__despacho__empleado"), pk=pk)
    return _popup_credito(request, credito.cuenta, credito)


@require_POST
@requiere_permiso("creditos", "eliminar")
def quitar_credito(request, pk):
    credito = get_object_or_404(Credito.objects.select_related("cliente", "cuenta"), pk=pk)
    try:
        servicio.quitar_credito(credito, request.user)
        messages.success(request, f"Crédito de {credito.cliente} quitado.")
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    return _ir(request, _volver(request, credito.cuenta))


@require_POST
@requiere_permiso("creditos", "cobrar")
def deshacer_cobro(request, pk):
    credito = get_object_or_404(Credito.objects.select_related("cliente", "cuenta"), pk=pk)
    _, campos_devueltos = devoluciones_de_entregas(request)
    try:
        with transaction.atomic():
            _guardar_devueltos(request, credito.cuenta, campos_devueltos)
            servicio.deshacer_cobro(credito, request.user)
        messages.success(request, f"Cobro deshecho: el crédito de {credito.cliente} vuelve a estar pendiente.")
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    return _ir(request, _volver(request, credito.cuenta))


@requiere_permiso("creditos", "cobrar")
def cobrar_credito(request, pk):
    """Popup para registrar que el negocio cobró el crédito (en En reparto o en Entregas)."""
    credito = get_object_or_404(Credito.objects.select_related("cliente", "cuenta__despacho__empleado"), pk=pk)
    volver = _volver(request, credito.cuenta)
    form = CobroCreditoForm(request.POST or None)
    _, campos_devueltos = devoluciones_de_entregas(request)  # escritas en Entregas y aún sin guardar
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                _guardar_devueltos(request, credito.cuenta, campos_devueltos)
                servicio.cobrar_credito(credito, form.cleaned_data["medio_pago"], request.user)
            messages.success(request, f"Cobro registrado: {credito.cliente} pagó {formato_cop(credito.valor)}.")
            return _ir(request, volver)
        except ValidationError as error:
            for mensaje in mensajes_de(error):
                form.add_error(None, mensaje)
    contexto = {"form": form, "credito": credito, "medios": Credito.Medio.choices, "volver": volver, "campos_devueltos": campos_devueltos}
    return render_popup(request, "operacion/cobrar_credito.html", contexto)
