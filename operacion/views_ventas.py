"""Ventas: venta genérica de contado (con o sin repartidor), su detalle y su anulación."""

from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalogo.models import Producto
from core.formato import formato_cop
from core.permisos import puede, requiere_permiso
from personas.models import Cliente, Empleado

from . import servicios, ventas as reglas
from .models import Venta, VentaItem
from .views import es_htmx, leer_fecha, mensajes_de, navegacion_dia, pk_o_none, render_popup, volver_seguro


def url_ventas(fecha=None):
    url = reverse("ventas")
    if fecha and fecha != timezone.localdate():
        return f"{url}?{urlencode({'fecha': fecha.isoformat()})}"
    return url


def items_venta():
    return Prefetch("items", queryset=VentaItem.objects.select_related("producto"))


@requiere_permiso("ventas")
def ventas(request):
    fecha = leer_fecha(request.GET.get("fecha"))
    del_dia = list(
        Venta.objects.filter(fecha=fecha)
        .select_related("vendedor", "cliente", "creado_por")
        .prefetch_related(items_venta())
        .order_by("-creado_en", "-pk")
    )
    activas = [v for v in del_dia if v.activo]
    return render(
        request,
        "operacion/ventas.html",
        {
            **navegacion_dia(fecha),
            "es_hoy": fecha == timezone.localdate(),
            "ventas": del_dia,
            "total_dia": sum(v.total for v in activas),
            "n_activas": len(activas),
            "ganancia_dia": sum(v.comision for v in activas),
            "directas": sum(v.total for v in activas if v.vendedor_id is None),
            "puede_crear": puede(request.user, "ventas", "crear"),
            "volver": request.get_full_path(),
        },
    )


def leer_lineas(datos):
    """[(producto, cantidad)] desde las filas del formulario («producto» y «cantidad» repetidos)."""
    productos, cantidades = datos.getlist("producto"), datos.getlist("cantidad")
    if len(productos) != len(cantidades):
        raise ValidationError("El formulario llegó incompleto. Recarga la página e intenta de nuevo.")
    por_id = Producto.objects.filter(activo=True).in_bulk([p for p in productos if p.isdigit()])
    lineas = []
    for producto_id, cantidad in zip(productos, cantidades):
        producto = por_id.get(int(producto_id)) if producto_id.isdigit() else None
        if producto is None:
            raise ValidationError("Elige un producto en cada fila.")
        lineas.append((producto, servicios.leer_cantidad(cantidad)))
    return lineas


def filas_js(datos=None):
    """Filas para Alpine: las que el usuario escribió (si hubo error) o una vacía."""
    if datos is None:
        return [{"producto": "", "texto": "", "unidad": "", "cantidad": "1", "costo": None}]
    productos = Producto.objects.in_bulk([p for p in datos.getlist("producto") if p.isdigit()])
    filas = []
    for producto_id, cantidad in zip(datos.getlist("producto"), datos.getlist("cantidad")):
        producto = productos.get(pk_o_none(producto_id))
        filas.append(
            {
                "producto": producto.pk if producto else "",
                "texto": producto.nombre if producto else "",
                "unidad": producto.unidad_corta if producto else "",
                "cantidad": cantidad,
                "costo": producto.costo_unitario if producto else None,
            }
        )
    return filas or filas_js()


@requiere_permiso("ventas", "crear")
def nueva_venta(request):
    errores = []
    datos = request.POST if request.method == "POST" else None
    if datos is not None:
        try:
            vendedor = cliente = None
            # Un nombre escrito pero no elegido de la lista llega sin id: no se guarda como venta directa.
            if datos.get("vendedor_texto", "").strip() and not datos.get("vendedor"):
                raise ValidationError("Elige el vendedor de la lista de sugerencias, o borra el nombre si es una venta directa.")
            if datos.get("cliente_texto", "").strip() and not datos.get("cliente"):
                raise ValidationError("Elige el cliente de la lista de sugerencias (o créalo), o borra el nombre.")
            if datos.get("vendedor"):
                vendedor = Empleado.objects.filter(pk=pk_o_none(datos["vendedor"]), activo=True).first()
                if vendedor is None:
                    raise ValidationError("Elige el vendedor de la lista, o déjalo vacío si es una venta directa.")
            if datos.get("cliente"):
                cliente = Cliente.objects.filter(pk=pk_o_none(datos["cliente"]), activo=True).first()
                if cliente is None:
                    raise ValidationError("Elige el cliente de la lista, o déjalo vacío.")
            fecha = leer_fecha(datos.get("fecha"))
            venta = reglas.registrar_venta(
                fecha, vendedor, cliente, datos.get("medio_pago", ""), leer_lineas(datos), request.user, datos.get("nota", "")
            )
            texto = f"Venta {venta.codigo} por {formato_cop(venta.total)} registrada"
            if venta.comision:
                texto += f": se suman {formato_cop(venta.comision)} a la ganancia acumulada de {vendedor}"
            messages.success(request, texto + ".")
            destino = url_ventas(venta.fecha)
            if es_htmx(request):
                respuesta = HttpResponse()
                respuesta["HX-Redirect"] = destino
                return respuesta
            return redirect(destino)
        except ValidationError as error:
            errores = mensajes_de(error)

    vendedor_sel = Empleado.objects.filter(pk=pk_o_none((datos or {}).get("vendedor"))).first() if datos else None
    cliente_sel = Cliente.objects.filter(pk=pk_o_none((datos or {}).get("cliente"))).first() if datos else None
    contexto = {
        "errores": errores,
        "filas_js": filas_js(datos),
        "vendedor_sel": vendedor_sel,
        "porcentaje_sel": vendedor_sel.porcentaje_ganancia if vendedor_sel and vendedor_sel.es_repartidor else 0,
        "cliente_sel": cliente_sel,
        "fecha_sel": (datos or {}).get("fecha") or leer_fecha(request.GET.get("fecha")).isoformat(),
        "hoy": timezone.localdate(),
        "medio_sel": (datos or {}).get("medio_pago", Venta.Medio.EFECTIVO),
        "medios": Venta.Medio.choices,
        "nota": (datos or {}).get("nota", ""),
        "largo_nota": reglas.LARGO_NOTA,
        "puede_crear_cliente": puede(request.user, "clientes", "crear_rapido"),
    }
    # 200 también con errores: htmx no reemplaza el contenido de respuestas 4xx.
    return render_popup(request, "operacion/nueva_venta.html", contexto)


@requiere_permiso("ventas")
def ver_venta(request, pk):
    venta = get_object_or_404(
        Venta.objects.select_related("vendedor", "cliente", "creado_por", "anulada_por").prefetch_related(items_venta()),
        pk=pk,
    )
    contexto = {
        "venta": venta,
        "volver": volver_seguro(request, request.GET.get("volver"), url_ventas(venta.fecha)),
        "puede_anular": venta.activo and puede(request.user, "ventas", "anular"),
        "largo_motivo": servicios.LARGO_MOTIVO,
    }
    return render_popup(request, "operacion/ver_venta.html", contexto)


@require_POST
@requiere_permiso("ventas", "anular")
def anular_venta(request, pk):
    venta = get_object_or_404(Venta, pk=pk)
    volver = volver_seguro(request, request.POST.get("volver"), url_ventas(venta.fecha))
    try:
        reglas.anular_venta(venta, request.POST.get("motivo", ""), request.user)
        messages.success(request, f"Venta {venta.codigo} anulada.")
    except ValidationError as error:
        for mensaje in mensajes_de(error):
            messages.error(request, mensaje)
    if es_htmx(request):
        respuesta = HttpResponse()
        respuesta["HX-Redirect"] = volver
        return respuesta
    return redirect(volver)
