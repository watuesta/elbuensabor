"""Entregas (mockup 06): recibir cuentas de los repartidores, devoluciones, créditos y comisión."""

from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Prefetch, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.formato import formato_porcentaje
from core.permisos import puede, requiere_permiso
from personas.models import Empleado

from . import entregas as servicio
from .forms import CreditoForm
from .models import ComisionMovimiento, CuentaDia, Credito, Despacho, DespachoItem, Recepcion
from .views import es_htmx, leer_fecha, mensajes_de, pk_o_none, render_popup, volver_seguro

DIAS_TIRA = 5


# ───────── Parámetros de navegación ─────────


def parametros(request):
    """Lo que dice la URL: día, pestaña, vendedor filtrado, cuenta elegida y «recibir juntos»."""
    datos = request.GET
    return {
        "fecha": leer_fecha(datos.get("fecha")),
        "pestana": "dia" if datos.get("pestana") == "dia" else "todo",
        "vendedor": pk_o_none(datos.get("vendedor")),
        "cuenta": pk_o_none(datos.get("cuenta")),
        "juntos": pk_o_none(datos.get("juntos")),
    }


def consulta(fecha=None, pestana="todo", vendedor=None, cuenta=None, juntos=None, credito=None, **_):
    valores = {
        "fecha": fecha.isoformat() if fecha and fecha != timezone.localdate() else None,
        "pestana": pestana if pestana != "todo" else None,
        "vendedor": vendedor,
        "cuenta": cuenta,
        "juntos": juntos,
        "credito": credito,  # crédito que se está editando
    }
    return urlencode({clave: valor for clave, valor in valores.items() if valor})


def url_entregas(**valores):
    texto = consulta(**valores)
    return f"{reverse('entregas')}?{texto}" if texto else reverse("entregas")


def volver_a(request, **cambios):
    return redirect(url_entregas(**{**parametros(request), **cambios}))


def avisar(request, error):
    for mensaje in mensajes_de(error):
        messages.error(request, mensaje)


# ───────── Consultas ─────────


def cuentas_base():
    items = Prefetch("despacho__items", queryset=DespachoItem.objects.select_related("producto").order_by("pk"))
    creditos = Prefetch("creditos", queryset=Credito.objects.select_related("cliente", "pagado_por").order_by("fecha", "pk"))
    return CuentaDia.objects.select_related(
        "despacho__empleado", "recepcion__creado_por", "actualizado_por"
    ).prefetch_related(items, creditos)


def con_datos(cuenta, hoy):
    """Agrega a la cuenta lo que muestra la lista: total despachado, productos y antigüedad."""
    items = cuenta.despacho.items.all()
    cuenta.despachado = sum(item.total for item in items)
    cuenta.n_productos = len(items)
    cuenta.dias = (hoy - cuenta.fecha).days
    cuenta.n_creditos = len(cuenta.creditos.all())
    return cuenta


def agrupar(cuentas):
    """Un grupo por vendedor, el que tiene la cuenta más vieja primero."""
    grupos = {}
    for cuenta in cuentas:
        grupo = grupos.setdefault(cuenta.empleado.pk, {"empleado": cuenta.empleado, "cuentas": []})
        grupo["cuentas"].append(cuenta)
    lista = list(grupos.values())
    for grupo in lista:
        grupo["cuentas"].sort(key=lambda c: c.fecha)
        sin_recibir = [c for c in grupo["cuentas"] if not c.recibida]
        grupo["total"] = sum(c.despachado for c in sin_recibir)
        grupo["n_pendientes"] = len(sin_recibir)
        grupo["n_creditos"] = sum(c.n_creditos for c in grupo["cuentas"])
    lista.sort(key=lambda g: (g["cuentas"][0].fecha, g["empleado"].nombre_completo))
    return lista


def tira_de_dias(fecha, hoy, pendientes):
    """Los 5 días alrededor del elegido (sin pasar de hoy si se puede) con su estado."""
    adelante = min(2, max(0, (hoy - fecha).days))
    fin = fecha + timedelta(days=adelante)
    dias = [fin - timedelta(days=n) for n in range(DIAS_TIRA - 1, -1, -1)]
    con_despacho = set(
        Despacho.objects.filter(fecha__range=(dias[0], dias[-1]), estado=Despacho.Estado.EN_REPARTO).values_list("fecha", flat=True)
    )
    por_dia = {}
    for cuenta in pendientes:
        por_dia[cuenta.fecha] = por_dia.get(cuenta.fecha, 0) + 1
    return [
        {"fecha": dia, "pendientes": por_dia.get(dia, 0), "con_despacho": dia in con_despacho, "elegido": dia == fecha, "es_hoy": dia == hoy}
        for dia in dias
    ]


def fechas_en_texto(fechas):
    """[17, 18, 19 dic] -> "17, 18 y 19 dic"."""
    numeros = [str(f.day) for f in fechas]
    texto = numeros[0] if len(numeros) == 1 else ", ".join(numeros[:-1]) + " y " + numeros[-1]
    return texto


# ───────── Página ─────────


@requiere_permiso("entregas")
def entregas(request):
    return render_entregas(request)


@requiere_permiso("entregas")
def version_entregas(request):
    """Para el aviso «Hay cambios nuevos»: la huella actual de lo que muestra Entregas."""
    return JsonResponse({"version": servicio.version()})


def render_entregas(request, form_credito=None, credito_editando=None, cierre=None):
    p = parametros(request)
    hoy = timezone.localdate()
    fecha = p["fecha"]
    base = cuentas_base()
    pendientes = [con_datos(c, hoy) for c in base.filter(pk__in=servicio.pendientes()).order_by("despacho__fecha", "pk")]

    if p["pestana"] == "dia":
        en_lista = [
            con_datos(c, hoy)
            for c in base.filter(despacho__fecha=fecha, despacho__estado=Despacho.Estado.EN_REPARTO)
        ]
    else:
        en_lista = pendientes
    vendedor_filtro = Empleado.objects.filter(pk=p["vendedor"]).first() if p["vendedor"] else None
    if vendedor_filtro:
        en_lista = [c for c in en_lista if c.empleado.pk == vendedor_filtro.pk]
    grupos = agrupar(en_lista)

    # Repartidores con varios días sin entregar (alerta con «Recibir los N días juntos»).
    alertas = []
    for grupo in agrupar(pendientes):
        if len(grupo["cuentas"]) >= 2:
            fechas = [c.fecha for c in grupo["cuentas"]]
            grupo["fechas_texto"] = fechas_en_texto(fechas)
            grupo["mes"] = fechas[-1]
            alertas.append(grupo)

    # Lo que se ve a la derecha: varios días juntos, una cuenta elegida o la primera pendiente de la lista.
    juntas = []
    if p["juntos"]:
        juntas = [c for c in pendientes if c.empleado.pk == p["juntos"]]
    seleccion = None
    if not juntas:
        if p["cuenta"]:
            seleccion = base.filter(pk=p["cuenta"], despacho__estado=Despacho.Estado.EN_REPARTO).first()
            if seleccion:
                con_datos(seleccion, hoy)
        if seleccion is None:
            visibles = [c for g in grupos for c in g["cuentas"]]
            seleccion = next((c for c in visibles if not c.recibida), visibles[0] if visibles else None)

    nav = {**p, "cuenta": seleccion.pk if seleccion else None, "juntos": p["juntos"] if juntas else None}
    contexto = {
        "fecha": fecha,
        "hoy": hoy,
        "es_hoy": fecha == hoy,
        "anterior": fecha - timedelta(days=1),
        "siguiente": fecha + timedelta(days=1),
        "tira": tira_de_dias(fecha, hoy, pendientes),
        "pestana": p["pestana"],
        "n_dia": sum(1 for c in pendientes if c.fecha == fecha),
        "n_todo": len(pendientes),
        "vendedor_filtro": vendedor_filtro,
        "grupos": grupos,
        "alertas": alertas,
        "total_pendiente": sum(c.despachado for c in pendientes),
        "consulta": consulta(**nav),
        "nav": nav,
        "creditos_por_cobrar": Credito.objects.filter(pagado=False).select_related("cliente", "vendedor", "cuenta__despacho").order_by("fecha", "pk"),
        "version": servicio.version(),
        "puede_recibir": puede(request.user, "entregas", "recibir"),
        "puede_credito": puede(request.user, "creditos", "crear"),
        "puede_cobrar": puede(request.user, "creditos", "cobrar"),
        "puede_pagar_comision": puede(request.user, "entregas", "pagar_comision"),
        "puede_crear_cliente": puede(request.user, "clientes", "crear_rapido"),
        "modos": CuentaDia.ModoComision,
        "medios": Recepcion.Medio.choices,
    }
    cierre = cierre or {}
    if juntas:
        contexto.update(detalle_juntos(juntas, cierre))
        vendedor_sel = juntas[0].empleado
    elif seleccion:
        contexto.update(detalle_cuenta(request, seleccion, form_credito, credito_editando, cierre))
        vendedor_sel = seleccion.empleado
    else:
        vendedor_sel = None
    if vendedor_sel:
        contexto.update(estado_de_cuenta(vendedor_sel, hoy))
    contexto["vendedor_sel"] = vendedor_sel
    respuesta = render(request, "operacion/entregas.html", contexto)
    if request.method == "POST":
        # Error al guardar: se muestra la página con lo escrito, pero la dirección del navegador queda
        # en la de Entregas (no en la del formulario, que solo acepta POST y al recargar daría 405).
        respuesta["HX-Replace-Url"] = url_entregas(**parametros(request))
    return respuesta


def datos_cierre(cierre, modo_por_defecto=CuentaDia.ModoComision.PAGAR_HOY):
    return {
        "modo": cierre.get("modo") or modo_por_defecto,
        "monto": cierre.get("monto", ""),
        "medio": cierre.get("medio") or Recepcion.Medio.EFECTIVO,
        "efectivo": cierre.get("efectivo", ""),
        "transferencia": cierre.get("transferencia", ""),
    }


def cuenta_js(cuenta, t):
    """Lo que necesita la vista previa de Alpine para recalcular mientras se escribe."""
    return {
        "items": [
            {
                "id": i.pk,
                "total": i.total,
                "precio": i.precio_unitario,
                "cantidad": f"{i.cantidad.normalize():f}",
                "devuelto": f"{i.devuelto.normalize():f}".replace(".", ","),
            }
            for i in cuenta.despacho.items.all()
        ],
        "creditos": t.creditos,
        "porcentaje": float(t.porcentaje),
    }


def cobrados_antes(cuentas):
    """Créditos que el negocio cobró antes de recibir la cuenta: el vendedor no entrega ese valor."""
    return sum(c.valor for cuenta in cuentas for c in cuenta.creditos.all() if c.cobrado_antes_de_entregar)


def ganancia_pagada_al_recibir(cuenta):
    pagadas = cuenta.comisiones.filter(tipo=ComisionMovimiento.Tipo.PAGADA)
    return pagadas.aggregate(s=Sum("valor"))["s"] or 0


def detalle_cuenta(request, cuenta, form_credito, credito_editando, cierre):
    t = servicio.totales(cuenta)
    if credito_editando is None and not cuenta.recibida:
        # Los créditos por productos se editan en su popup, no en este formulario de monto.
        credito_editando = (
            cuenta.creditos.filter(pk=pk_o_none(request.GET.get("credito")), items__isnull=True).select_related("cliente").first()
        )
    if form_credito is None:
        if credito_editando:
            form_credito = CreditoForm(
                credito=credito_editando,
                initial={"cliente": credito_editando.cliente_id, "valor": credito_editando.valor, "fecha": credito_editando.fecha, "detalle": credito_editando.detalle},
            )
        else:
            form_credito = CreditoForm(initial={"fecha": cuenta.fecha})
    cliente_sel = None
    if form_credito.is_bound:
        cliente_sel = form_credito.cleaned_data.get("cliente") if hasattr(form_credito, "cleaned_data") else None
    elif credito_editando:
        cliente_sel = credito_editando.cliente
    cierre = datos_cierre(cierre)
    contexto = {
        "cuenta": cuenta,
        "items": cuenta.despacho.items.all(),
        "creditos": cuenta.creditos.prefetch_related("items__item__producto"),
        "t": t,
        "form_credito": form_credito,
        "credito_editando": credito_editando,
        "cliente_sel": cliente_sel,
        "cierre": cierre,
        "cierre_js": {"cuentas": [cuenta_js(cuenta, t)], **cierre},
        "a_recibir_pagando": t.dinero_a_recibir(CuentaDia.ModoComision.PAGAR_HOY),
        # Cuenta recibida: qué parte de su ganancia se quedó ese día y cuál quedó acumulada.
        # (del libro: con varios días juntos, el reparto entre días lo hizo el servidor al recibir).
        "ganancia_hoy": ganancia_pagada_al_recibir(cuenta) if cuenta.recibida else 0,
        "ganancia_acumulada": t.comision - ganancia_pagada_al_recibir(cuenta) if cuenta.recibida else 0,
        "cobrados": cobrados_antes([cuenta]),
    }
    if cuenta.recibida and cuenta.recepcion_id:
        contexto["recibidas_juntas"] = list(
            CuentaDia.objects.filter(recepcion_id=cuenta.recepcion_id).exclude(pk=cuenta.pk).select_related("despacho").order_by("despacho__fecha")
        )
    return contexto


def detalle_juntos(cuentas, cierre):
    filas = [(cuenta, servicio.totales(cuenta)) for cuenta in cuentas]
    cierre = datos_cierre(cierre)
    return {
        "juntas": filas,
        "juntas_vendido": sum(t.vendido for _, t in filas),
        "juntas_creditos": sum(t.creditos for _, t in filas),
        "juntas_comision": sum(t.comision for _, t in filas),
        "juntas_creditos_n": sum(len(c.creditos.all()) for c, _ in filas),
        "juntas_porcentajes_texto": " / ".join(formato_porcentaje(p) for p in sorted({t.porcentaje for _, t in filas})),
        "etiqueta_juntos": f"Recibir los {len(filas)} días",
        "cobrados": cobrados_antes(c for c, _ in filas),
        "cierre": cierre,
        "cierre_js": {"cuentas": [cuenta_js(c, t) for c, t in filas], **cierre},
    }


def estado_de_cuenta(vendedor, hoy):
    """Trazabilidad del vendedor: días sin recibir y los últimos recibidos, créditos por cobrar y ganancia sin pagar."""
    base = cuentas_base().filter(despacho__empleado=vendedor, despacho__estado=Despacho.Estado.EN_REPARTO)
    sin_recibir = list(base.exclude(estado=CuentaDia.Estado.RECIBIDA))
    recibidas = list(base.filter(estado=CuentaDia.Estado.RECIBIDA).order_by("-despacho__fecha")[:5])
    dias = sorted((con_datos(c, hoy) for c in sin_recibir + recibidas), key=lambda c: c.fecha)
    for cuenta in dias:
        cuenta.total_creditos_vista = sum(cr.valor for cr in cuenta.creditos.all())
    creditos = list(
        Credito.objects.filter(vendedor=vendedor, pagado=False).select_related("cliente", "cuenta__despacho").order_by("fecha", "pk")
    )
    return {
        "estado_dias": dias,
        "estado_creditos": creditos,
        "estado_creditos_total": sum(c.valor for c in creditos),
        "saldo_comision": servicio.saldo_comision(vendedor),
    }


# ───────── Acciones ─────────


def _cuenta_o_404(pk):
    return get_object_or_404(CuentaDia.objects.select_related("despacho__empleado"), pk=pk, despacho__estado=Despacho.Estado.EN_REPARTO)


def _guardar_devoluciones_del_post(request, cuenta):
    """Las devoluciones viajan con cada acción de la cuenta para no perder lo escrito. Falla con ValidationError."""
    devueltos = servicio.leer_devueltos(request.POST)
    if devueltos:
        return servicio.guardar_devoluciones(cuenta, devueltos, request.user)
    return 0


@require_POST
@requiere_permiso("entregas", "recibir")
def guardar_devoluciones(request, pk):
    cuenta = _cuenta_o_404(pk)
    try:
        cambiados = _guardar_devoluciones_del_post(request, cuenta)
        messages.success(request, "Devoluciones guardadas." if cambiados else "No había cambios en las devoluciones.")
    except ValidationError as error:
        avisar(request, error)
    return volver_a(request, cuenta=cuenta.pk)


def _formulario_credito(request, cuenta, credito=None):
    try:
        _guardar_devoluciones_del_post(request, cuenta)
    except ValidationError as error:
        avisar(request, error)
        return volver_a(request, cuenta=cuenta.pk)
    form = CreditoForm(request.POST, credito=credito)
    if form.is_valid():
        datos = form.cleaned_data
        try:
            if credito is None:
                guardado = servicio.agregar_credito(cuenta, datos["cliente"], datos["valor"], datos["fecha"], datos["detalle"], request.user)
                messages.success(request, f"Crédito agregado: {guardado.cliente} debe {servicio.formato_cop(guardado.valor)}.")
            else:
                guardado = servicio.editar_credito(credito, datos["cliente"], datos["valor"], datos["fecha"], datos["detalle"], request.user)
                messages.success(request, f"Crédito de {guardado.cliente} guardado.")
            return volver_a(request, cuenta=cuenta.pk)
        except ValidationError as error:
            form.add_error(None, error)
    # Con errores se vuelve a mostrar la página con lo escrito (200: htmx no reemplaza respuestas 4xx).
    return render_entregas(request, form_credito=form, credito_editando=credito)


@require_POST
@requiere_permiso("entregas", "recibir")  # en Entregas, además, se guardan las devoluciones
@requiere_permiso("creditos", "crear")
def agregar_credito(request, pk):
    return _formulario_credito(request, _cuenta_o_404(pk))


@require_POST
@requiere_permiso("creditos", "editar")
def editar_credito(request, pk):
    credito = get_object_or_404(Credito.objects.select_related("cuenta__despacho__empleado"), pk=pk, items__isnull=True)  # por productos: popup
    return _formulario_credito(request, credito.cuenta, credito)


@require_POST
@requiere_permiso("creditos", "eliminar")
def quitar_credito(request, pk):
    credito = get_object_or_404(Credito.objects.select_related("cliente", "cuenta"), pk=pk)
    try:
        _guardar_devoluciones_del_post(request, credito.cuenta)
        servicio.quitar_credito(credito, request.user)
        messages.success(request, f"Crédito de {credito.cliente} quitado.")
    except ValidationError as error:
        avisar(request, error)
    return volver_a(request, cuenta=credito.cuenta_id)


@require_POST
@requiere_permiso("entregas", "recibir")
def recibir(request):
    ids = [pk_o_none(valor) for valor in request.POST.getlist("cuentas")]
    cuentas = list(
        CuentaDia.objects.filter(pk__in=[i for i in ids if i], despacho__estado=Despacho.Estado.EN_REPARTO).select_related("despacho__empleado")
    )
    try:
        if len(cuentas) == 1:
            _guardar_devoluciones_del_post(request, cuentas[0])
        datos = request.POST
        medio = datos.get("medio", "")
        monto = servicio.leer_pesos(datos.get("monto"), "el monto recibido")
        efectivo = transferencia = 0
        if medio == Recepcion.Medio.MIXTO:
            efectivo = servicio.leer_pesos(datos.get("efectivo"), "lo recibido en efectivo")
            transferencia = servicio.leer_pesos(datos.get("transferencia"), "lo recibido por transferencia")
        recepcion = servicio.recibir_cuentas(
            cuentas, datos.get("modo", ""), monto, medio, request.user, efectivo=efectivo, transferencia=transferencia
        )
    except ValidationError as error:
        avisar(request, error)
        return render_entregas(request, cierre=request.POST)
    dias = fechas_en_texto(sorted(c.fecha for c in cuentas))
    cuadre = "Cuadra." if recepcion.diferencia == 0 else (
        f"Sobran {servicio.formato_cop(recepcion.diferencia)}." if recepcion.diferencia > 0 else f"Faltan {servicio.formato_cop(-recepcion.diferencia)}."
    )
    messages.success(
        request,
        f"Cuenta{'s' if len(cuentas) > 1 else ''} de {recepcion.vendedor} recibida{'s' if len(cuentas) > 1 else ''} ({dias} {cuentas[0].fecha:%m/%Y}). "
        f"Recibido {servicio.formato_cop(recepcion.monto_recibido)}. {cuadre}",
    )
    return volver_a(request, cuenta=None, juntos=None)


@requiere_permiso("entregas", "pagar_comision")
def pagar_comision(request, empleado):
    empleado = get_object_or_404(Empleado, pk=empleado)
    volver = volver_seguro(request, request.POST.get("volver") or request.GET.get("volver"), reverse("entregas"))
    errores = []
    if request.method == "POST":
        try:
            valor = servicio.leer_pesos(request.POST.get("valor"), "el valor a pagar")
            servicio.pagar_comision(empleado, valor, request.user)
            messages.success(request, f"Ganancia pagada a {empleado}: {servicio.formato_cop(valor)}.")
            if es_htmx(request):
                respuesta = HttpResponse()
                respuesta["HX-Redirect"] = volver
                return respuesta
            return redirect(volver)
        except ValidationError as error:
            errores = mensajes_de(error)
    saldo = servicio.saldo_comision(empleado)
    contexto = {
        "empleado": empleado,
        "saldo": saldo,
        "valor": request.POST.get("valor", "") if errores else servicio.formato_cop(saldo).removeprefix("$"),
        "errores": errores,
        "volver": volver,
    }
    return render_popup(request, "operacion/pagar_comision.html", contexto)
