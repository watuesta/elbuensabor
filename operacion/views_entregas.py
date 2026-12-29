"""Entregas (mockup 06): recibir cuentas de los repartidores, devoluciones, créditos y comisión."""

import re
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Case, Exists, F, OuterRef, Prefetch, Q, Sum, When
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.formato import formato_porcentaje
from core.permisos import puede, requiere_permiso
from core.popups import redirigir
from personas.models import Empleado

from . import entregas as servicio
from .models import Abono, AbonoDia, ComisionMovimiento, CuentaDia, Credito, Despacho, DespachoItem, Reapertura, Recepcion
from .views import es_htmx, leer_fecha, mensajes_de, pk_o_none, render_popup, volver_seguro

DIAS_TIRA = 5
# Pestañas de «Cuentas»: por recibir del día elegido (la de entrada), recibidas de ese día y todo lo pendiente.
PESTANAS = ("dia", "recibidas", "todo")


# ───────── Parámetros de navegación ─────────


def parametros(request):
    """Lo que dice la URL: día, pestaña, vendedor filtrado, cuenta elegida y «recibir juntos»."""
    datos = request.GET
    return {
        "fecha": leer_fecha(datos.get("fecha")),
        "pestana": datos.get("pestana") if datos.get("pestana") in PESTANAS else "dia",
        "vendedor": pk_o_none(datos.get("vendedor")),
        "cuenta": pk_o_none(datos.get("cuenta")),
        "juntos": leer_juntos(datos.get("juntos")),
    }


def leer_juntos(texto):
    """«Recibir juntos»: el id del repartidor, o «r<id>» para los días de una entrega reabierta."""
    texto = str(texto or "")
    if texto.startswith("r"):
        return texto if pk_o_none(texto[1:]) else None
    return pk_o_none(texto)


def dias_juntos(pendientes, juntos):
    """Las cuentas que se reciben con un solo pago. Una entrega reabierta no se mezcla con las demás."""
    if not juntos:
        return []
    if isinstance(juntos, str):
        return [c for c in pendientes if c.recepcion_id == int(juntos[1:])]
    return [c for c in pendientes if c.empleado.pk == juntos and not c.reabierta]


def consulta(fecha=None, pestana="dia", vendedor=None, cuenta=None, juntos=None, fijar_fecha=False, **_):
    """Parámetros de la URL. Hoy no se escribe, salvo con `fijar_fecha` (formularios que pueden enviarse pasada la medianoche)."""
    valores = {
        "fecha": fecha.isoformat() if fecha and (fijar_fecha or fecha != timezone.localdate()) else None,
        "pestana": pestana if pestana != "dia" else None,
        "vendedor": vendedor,
        "cuenta": cuenta,
        "juntos": juntos,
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
    items = Prefetch("despacho__items", queryset=DespachoItem.objects.select_related("producto", "creado_por").order_by("pk"))
    creditos = Prefetch("creditos", queryset=Credito.objects.select_related("cliente", "pagado_por", "cobrado_en").order_by("fecha", "pk"))
    partes = Prefetch("partes", queryset=AbonoDia.objects.select_related("abono"))
    return CuentaDia.objects.select_related(
        "despacho__empleado", "recepcion__creado_por", "actualizado_por"
    ).prefetch_related(items, creditos, partes)


def con_datos(cuenta, hoy):
    """Agrega a la cuenta lo que muestra la lista: total despachado, productos y antigüedad."""
    items = cuenta.despacho.items.all()
    cuenta.despachado = sum(item.total for item in items)
    cuenta.n_productos = len(items)
    cuenta.dias = (hoy - cuenta.fecha).days
    cuenta.n_creditos = len(cuenta.creditos.all())
    # Lo que falta por entregar solo se calcula (y se muestra) si ya entregó una parte.
    if cuenta.abonado and not cuenta.recibida:
        a_recibir = servicio.totales(cuenta).dinero_a_recibir(CuentaDia.ModoComision.PAGAR_HOY)
        cuenta.falta = max(0, a_recibir - cuenta.abonado)
    return cuenta


def sin_entregar(cuentas):
    """Lo despachado que falta por recibir: sin lo que ya se entregó en parciales."""
    return sum(max(0, c.despachado - c.abonado) for c in cuentas)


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
        grupo["total"] = sin_entregar(sin_recibir)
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


def render_entregas(request, cierre=None):
    p = parametros(request)
    hoy = timezone.localdate()
    fecha = p["fecha"]
    base = cuentas_base()
    pendientes = [con_datos(c, hoy) for c in base.filter(pk__in=servicio.pendientes()).order_by("despacho__fecha", "pk")]

    # Lo que se ve en el detalle: varios días juntos, una cuenta elegida o (abajo) la primera de la lista.
    juntas = dias_juntos(pendientes, p["juntos"])
    seleccion = None
    if p["cuenta"] and not juntas:
        seleccion = base.filter(pk=p["cuenta"], despacho__estado=Despacho.Estado.EN_REPARTO).first()
        if seleccion:
            con_datos(seleccion, hoy)
            # Sin fecha en la dirección, manda la de la cuenta (p. ej. una página abierta antes de medianoche).
            if not request.GET.get("fecha") and p["pestana"] != "todo":
                p["fecha"] = fecha = seleccion.fecha
            # Un enlace a una cuenta del día abre la pestaña donde está: por recibir o recibidas.
            if seleccion.fecha == fecha and p["pestana"] != "todo":
                p["pestana"] = "recibidas" if seleccion.recibida else "dia"

    vendedor_filtro = Empleado.objects.filter(pk=p["vendedor"]).first() if p["vendedor"] else None

    def del_vendedor(cuentas):
        return [c for c in cuentas if not vendedor_filtro or c.empleado.pk == vendedor_filtro.pk]

    del_dia = del_vendedor(
        con_datos(c, hoy) for c in base.filter(despacho__fecha=fecha, despacho__estado=Despacho.Estado.EN_REPARTO)
    )
    listas = {
        "dia": [c for c in del_dia if not c.recibida],
        "recibidas": [c for c in del_dia if c.recibida],
        "todo": del_vendedor(pendientes),
    }
    grupos = agrupar(listas[p["pestana"]])

    # Repartidores con varios días sin entregar (alerta con «Recibir los N días juntos»).
    alertas = []
    for grupo in agrupar(c for c in pendientes if not c.reabierta):
        if len(grupo["cuentas"]) >= 2:
            fechas = [c.fecha for c in grupo["cuentas"]]
            grupo["fechas_texto"] = fechas_en_texto(fechas)
            grupo["mes"] = fechas[-1]
            alertas.append(grupo)

    if not juntas and seleccion is None and grupos:
        seleccion = grupos[0]["cuentas"][0]

    formato = "D j" if (fecha.year, fecha.month) == (hoy.year, hoy.month) else "D j b"
    texto_dia = "hoy" if fecha == hoy else f"del {date_format(fecha, formato).lower()}"
    nav = {**p, "cuenta": seleccion.pk if seleccion else None, "juntos": p["juntos"] if juntas else None}
    contexto = {
        "fecha": fecha,
        "hoy": hoy,
        "es_hoy": fecha == hoy,
        "texto_dia": texto_dia,  # «Por recibir hoy» o «Por recibir del dom 20»
        "texto_de_dia": "de hoy" if fecha == hoy else texto_dia,
        "anterior": fecha - timedelta(days=1),
        "siguiente": fecha + timedelta(days=1),
        "tira": tira_de_dias(fecha, hoy, pendientes),
        "pestana": p["pestana"],
        # Al cambiar de día se conserva «Recibidas»; «todos los días» no depende del día y pasa a «Por recibir».
        "pestana_dia": "recibidas" if p["pestana"] == "recibidas" else "dia",
        "n_dia": len(listas["dia"]),
        "n_recibidas": len(listas["recibidas"]),
        "n_del_dia": len(del_dia),
        "n_todo": len(listas["todo"]),
        "n_otros_dias": sum(1 for c in listas["todo"] if c.fecha != fecha),
        "total_dia": sin_entregar(listas["dia"]),
        "vendedor_filtro": vendedor_filtro,
        "grupos": grupos,
        "alertas": alertas,
        "total_pendiente": sin_entregar(listas["todo"]),
        "consulta": consulta(**nav, fijar_fecha=True),
        "nav": nav,
        "creditos_por_cobrar": Credito.objects.filter(pagado=False).select_related("cliente", "vendedor", "cuenta__despacho").order_by("fecha", "pk"),
        "version": servicio.version(),
        "puede_recibir": puede(request.user, "entregas", "recibir"),  # la cuenta en pantalla (abajo, si está reabierta)
        "puede_recibir_dias": puede(request.user, "entregas", "recibir"),  # las alertas de cualquier repartidor
        "puede_credito": puede(request.user, "creditos", "crear"),
        "puede_editar_credito": puede(request.user, "creditos", "editar"),
        "puede_cobrar": puede(request.user, "creditos", "cobrar"),
        "puede_pagar_comision": puede(request.user, "entregas", "pagar_comision"),
        "puede_anular_abono": puede(request.user, "entregas", "anular_abono"),
        "puede_crear_cliente": puede(request.user, "clientes", "crear_rapido"),
        "medios": Recepcion.Medio.choices,
    }
    # Entrega reabierta: solo la cambia quien puede reabrirla, y llega con lo que se había recibido.
    corrigiendo = juntas[0] if juntas else seleccion
    corrigiendo = corrigiendo if corrigiendo is not None and corrigiendo.reabierta else None
    contexto["puede_reabrir"] = puede(request.user, "entregas", "reabrir")
    contexto["corrigiendo"] = corrigiendo
    if corrigiendo:
        for permiso in ("puede_recibir", "puede_credito", "puede_editar_credito", "puede_cobrar", "puede_anular_abono"):
            contexto[permiso] = contexto[permiso] and contexto["puede_reabrir"]
        cierre = cierre or cierre_anterior(corrigiendo)
    actual = juntas[0] if juntas else seleccion
    if actual is not None and actual.recepcion_id:
        contexto["reaperturas"] = actual.recepcion.reaperturas.select_related("creado_por")
    cierre = cierre or {}
    if juntas:
        contexto.update(detalle_juntos(juntas, cierre))
        vendedor_sel = juntas[0].empleado
    elif seleccion:
        contexto.update(detalle_cuenta(seleccion, cierre))
        vendedor_sel = seleccion.empleado
    else:
        vendedor_sel = None
    # Lo acumulado de días anteriores (el detalle completo está en el popup «Estado de cuenta»).
    contexto["saldo_comision"] = servicio.saldo_comision(vendedor_sel) if vendedor_sel else 0
    contexto["vendedor_sel"] = vendedor_sel
    respuesta = render(request, "operacion/entregas.html", contexto)
    if request.method == "POST":
        # Error al guardar: se muestra la página con lo escrito, pero la dirección del navegador queda
        # en la de Entregas (no en la del formulario, que solo acepta POST y al recargar daría 405).
        respuesta["HX-Replace-Url"] = url_entregas(**parametros(request))
    return respuesta


def cierre_anterior(cuenta):
    """El formulario de una entrega reabierta, con lo que se había registrado la última vez."""
    antes = cuenta.recepcion.reaperturas.last().antes
    mixto = antes["medio_pago"] == Recepcion.Medio.MIXTO

    def pesos(valor):
        return servicio.formato_cop(valor).removeprefix("$")

    return {
        "medio": antes["medio_pago"],
        "efectivo": pesos(antes["efectivo"]) if mixto else "",
        "transferencia": pesos(antes["transferencia"]) if mixto else "",
        "creditos": antes["creditos"],
        # Lo que se escriba en el cierre se recuerda en esta pestaña del navegador: guardar una devolución o
        # un crédito recarga la página y no debe devolver lo escrito antes (static/js/app.js).
        "recordar": f"cierre-{cuenta.recepcion_id}-{cuenta.recepcion.reaperturas.count()}",
    }


def datos_cierre(cierre):
    marcados = cierre.getlist("cobrar_credito") if hasattr(cierre, "getlist") else cierre.get("creditos", [])
    return {
        "cobrar": [pk for pk in map(pk_o_none, marcados) if pk],  # créditos anteriores que trae (con error, se conservan)
        "medio": cierre.get("medio") or Recepcion.Medio.EFECTIVO,
        "efectivo": cierre.get("efectivo", ""),
        "transferencia": cierre.get("transferencia", ""),
        "recordar": cierre.get("recordar", "") if not hasattr(cierre, "getlist") else "",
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


def creditos_anteriores(vendedor, cuentas, cierre):
    """Créditos de días ya recibidos que el repartidor puede traer cobrados (y su parte para Alpine)."""
    recepcion = cuentas[0].recepcion if cuentas[0].reabierta else None
    lista = list(servicio.creditos_para_cobrar_en_entrega(vendedor, cuentas, recepcion))
    # Los que traía una entrega reabierta y ya no se pueden marcar: se avisa, porque lo recibido los incluía.
    faltan = servicio.creditos_que_trajo(recepcion) - {c.pk for c in lista}
    quedan = [f"{c.cliente} ({servicio.formato_cop(c.valor)}), ya cobrado" for c in Credito.objects.filter(pk__in=faltan).select_related("cliente")]
    if len(faltan) > len(quedan):
        quedan.append(f"{len(faltan) - len(quedan)} que ya no existe{'n' if len(faltan) - len(quedan) > 1 else ''}")
    return {
        "creditos_que_faltan": quedan,
        "creditos_anteriores": lista,
        "anteriores_js": [{"id": c.pk, "valor": c.valor} for c in lista],
        "cobrar": [pk for pk in cierre["cobrar"] if pk in {c.pk for c in lista}],
    }


def datos_de_abonos(cuentas):
    """Lo que las parciales agregan al detalle. El botón depende de lo que debe entre todos sus días, no
    solo en la cuenta que se ve."""
    abonado = sum(c.abonado for c in cuentas)
    abierta = not any(c.recibida or c.reabierta for c in cuentas)
    return {
        "abonado": abonado,
        "abonos": abonos_de(cuentas),
        "puede_abonar": abierta and servicio.dias_por_abonar(cuentas[0].empleado)[1] > 0,
        "salidas_exceso": servicio.salidas_de_un_exceso(cuentas) if abonado and not cuentas[0].recibida else "",
    }


def abonos_de(cuentas):
    """Las entregas parciales (también las anuladas) que cubren alguna de estas cuentas, con sus días."""
    partes = Prefetch("partes", queryset=AbonoDia.objects.select_related("cuenta__despacho").order_by("cuenta__despacho__fecha"))
    abonos = list(
        Abono.objects.filter(pk__in=AbonoDia.objects.filter(cuenta__in=cuentas).values("abono"), vendedor=cuentas[0].empleado)
        .select_related("creado_por", "anulado_por")
        .prefetch_related(partes)
    )
    for abono in abonos:
        # Si alguno de sus días ya se recibió, anularlo descuadraría esa entrega.
        abono.cerrado = any(parte.cuenta.recibida for parte in abono.partes.all())
    return abonos


def detalle_cuenta(cuenta, cierre):
    t = servicio.totales(cuenta)
    cierre = datos_cierre(cierre)
    anteriores = creditos_anteriores(cuenta.empleado, [cuenta], cierre) if not cuenta.recibida else {}
    contexto = {
        "cuenta": cuenta,
        "items": cuenta.despacho.items.all(),
        "creditos": cuenta.creditos.prefetch_related("items__item__producto"),
        "t": t,
        "cierre": cierre,
        "cierre_js": {"cuentas": [cuenta_js(cuenta, t)], **cierre, "abonado": cuenta.abonado, **_js_anteriores(anteriores)},
        **datos_de_abonos([cuenta]),
        **anteriores,
        "a_recibir_pagando": t.dinero_a_recibir(CuentaDia.ModoComision.PAGAR_HOY),
        # Cuenta recibida: qué parte de su ganancia se quedó ese día y cuál quedó acumulada.
        # (del libro: con varios días juntos, el reparto entre días lo hizo el servidor al recibir).
        "ganancia_hoy": ganancia_pagada_al_recibir(cuenta) if cuenta.recibida else 0,
        "ganancia_acumulada": t.comision - ganancia_pagada_al_recibir(cuenta) if cuenta.recibida else 0,
        "cobrados": cobrados_antes([cuenta]),
    }
    if cuenta.reabierta:
        n = cuenta.recepcion.cuentas.count()
        contexto["reabiertas_juntas"] = n if n > 1 else 0
    if cuenta.recibida and cuenta.recepcion_id:
        contexto["cobrados_en_entrega"] = list(cuenta.recepcion.creditos_cobrados.select_related("cliente", "cuenta__despacho"))
        contexto["recibidas_juntas"] = list(
            CuentaDia.objects.filter(recepcion_id=cuenta.recepcion_id).exclude(pk=cuenta.pk).select_related("despacho").order_by("despacho__fecha")
        )
    return contexto


def _js_anteriores(anteriores):
    return {"anteriores": anteriores.get("anteriores_js", []), "cobrar": anteriores.get("cobrar", [])}


def detalle_juntos(cuentas, cierre):
    filas = [(cuenta, servicio.totales(cuenta)) for cuenta in cuentas]
    cierre = datos_cierre(cierre)
    anteriores = creditos_anteriores(cuentas[0].empleado, cuentas, cierre)
    abonado = sum(c.abonado for c in cuentas)
    return {
        **datos_de_abonos(cuentas),
        "juntas": filas,
        "juntas_vendido": sum(t.vendido for _, t in filas),
        "juntas_creditos": sum(t.creditos for _, t in filas),
        "juntas_comision": sum(t.comision for _, t in filas),
        "juntas_creditos_n": sum(len(c.creditos.all()) for c, _ in filas),
        "juntas_porcentajes_texto": " / ".join(formato_porcentaje(p) for p in sorted({t.porcentaje for _, t in filas})),
        "etiqueta_juntos": f"Recibir los {len(filas)} días",
        "cobrados": cobrados_antes(c for c, _ in filas),
        "cierre": cierre,
        "cierre_js": {"cuentas": [cuenta_js(c, t) for c, t in filas], **cierre, "abonado": abonado, **_js_anteriores(anteriores)},
        **anteriores,
    }


def estado_de_cuenta(vendedor, hoy):
    """Trazabilidad del vendedor: días sin recibir y los últimos recibidos, créditos por cobrar y ganancia sin pagar."""
    base = cuentas_base().filter(despacho__empleado=vendedor, despacho__estado=Despacho.Estado.EN_REPARTO)
    sin_recibir = list(base.exclude(estado=CuentaDia.Estado.RECIBIDA))
    recibidas = list(base.filter(estado=CuentaDia.Estado.RECIBIDA).order_by("-despacho__fecha")[:5])
    dias = sorted((con_datos(c, hoy) for c in sin_recibir + recibidas), key=lambda c: c.fecha)
    for cuenta in dias:
        cuenta.total_creditos_vista = sum(cr.valor for cr in cuenta.creditos.all())
        cuenta.url = url_entregas(fecha=cuenta.fecha, pestana="dia", cuenta=cuenta.pk)
    creditos = list(
        Credito.objects.filter(vendedor=vendedor, pagado=False).select_related("cliente", "cuenta__despacho").order_by("fecha", "pk")
    )
    for credito in creditos:
        credito.url = url_entregas(fecha=credito.cuenta.despacho.fecha, pestana="dia", cuenta=credito.cuenta_id)
    # Lo de una entrega reabierta no cuenta hasta que se reciba otra vez (como en el saldo).
    pagos = (
        vendedor.comisiones.filter(tipo=ComisionMovimiento.Tipo.PAGADA, valor__gt=0)
        .filter(Q(cuenta__isnull=True) | Q(cuenta__estado=CuentaDia.Estado.RECIBIDA))
        .select_related("creado_por", "cuenta__despacho")
        # En una entrega corregida el pago se muestra (y se ordena) con la hora de la corrección.
        .annotate(momento=Case(
            When(Exists(Reapertura.objects.filter(recepcion=OuterRef("cuenta__recepcion"))), then=F("cuenta__recepcion__actualizado_en")),
            default=F("creado_en"),
        ))
        .order_by("-momento", "-pk")[:10]
    )
    return {
        "estado_pagos": pagos,
        "estado_dias": dias,
        "estado_por_recibir": sin_entregar(sin_recibir),
        "estado_n_por_recibir": len(sin_recibir),
        "estado_creditos": creditos,
        "estado_creditos_total": sum(c.valor for c in creditos),
        "saldo_comision": servicio.saldo_comision(vendedor),
    }


@requiere_permiso("entregas")
def estado_cuenta(request, empleado):
    """Popup «Estado de cuenta» del repartidor, desde la cabecera de su cuenta en Entregas."""
    vendedor = get_object_or_404(Empleado, pk=empleado)
    contexto = {
        "vendedor": vendedor,
        "actual": pk_o_none(request.GET.get("actual")),
        "volver": volver_seguro(request, request.GET.get("volver"), reverse("entregas")),
        "puede_pagar_comision": puede(request.user, "entregas", "pagar_comision"),
        **estado_de_cuenta(vendedor, timezone.localdate()),
    }
    return render_popup(request, "operacion/estado_cuenta.html", contexto)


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
    # «Recibir los N días» de una entrega reabierta: guarda lo escrito en este día antes de pasar a todos.
    a_juntos = "a_juntos" in request.POST and cuenta.reabierta
    try:
        cambiados = _guardar_devoluciones_del_post(request, cuenta)
        if cambiados or not a_juntos:
            avisar_de = messages.success if cambiados else messages.info
            avisar_de(request, "Devoluciones guardadas." if cambiados else "No había cambios en las devoluciones.")
        if a_juntos:
            return volver_a(request, pestana="todo", cuenta=None, juntos=f"r{cuenta.recepcion_id}")
    except ValidationError as error:
        avisar(request, error)
    return volver_a(request, cuenta=cuenta.pk)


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


def _leer_abono(request, vendedor):
    """Lo escrito en el popup, con los nombres que espera registrar_abono."""
    datos = request.POST
    medio = datos.get("medio", "")
    efectivo = transferencia = 0
    if medio == Recepcion.Medio.MIXTO:
        efectivo = servicio.leer_pesos(datos.get("efectivo"), "lo recibido en efectivo")
        transferencia = servicio.leer_pesos(datos.get("transferencia"), "lo recibido por transferencia")
    valor = servicio.leer_pesos(datos.get("valor"), "el valor que entrega")
    visto = int(datos["visto"]) if re.fullmatch(r"[0-9]{1,12}", datos.get("visto", "")) else None
    return {
        "vendedor": vendedor, "valor": valor, "medio": medio, "usuario": request.user,
        "efectivo": efectivo, "transferencia": transferencia, "visto": visto,
    }


def _ir_a(request, destino):
    if es_htmx(request):
        respuesta = HttpResponse()
        respuesta["HX-Redirect"] = destino
        return respuesta
    return redirect(destino)


@requiere_permiso("entregas", "recibir")
def registrar_abono(request, empleado):
    """Popup «Entrega parcial». Lleva las devoluciones escritas en la cuenta que se estaba viendo."""
    vendedor = get_object_or_404(Empleado, pk=empleado)
    volver = volver_seguro(request, request.POST.get("volver") or request.GET.get("volver"), reverse("entregas"))
    datos = request.POST if request.method == "POST" else request.GET
    pk = pk_o_none(datos.get("cuenta"))
    cuenta = CuentaDia.objects.filter(pk=pk, despacho__empleado=vendedor, despacho__estado=Despacho.Estado.EN_REPARTO).first() if pk else None
    campos = [(c, v) for c, v in datos.items() if c.startswith("devuelto_") and c[9:].isdigit()] if cuenta else []
    errores = []
    if request.method == "POST":
        try:
            with transaction.atomic():
                if campos:
                    _guardar_devoluciones_del_post(request, cuenta)
                abono = servicio.registrar_abono(**_leer_abono(request, vendedor))
            messages.success(request, f"Entrega parcial de {vendedor}: {servicio.formato_cop(abono.valor)}. La cuenta sigue abierta.")
            return _ir_a(request, volver)
        except ValidationError as error:
            errores = mensajes_de(error)
    # Vista previa con las devoluciones escritas, sin dejarlas guardadas.
    with transaction.atomic():
        if campos:
            try:
                with transaction.atomic():
                    servicio.guardar_devoluciones(cuenta, servicio.leer_devueltos(dict(campos)), request.user)
            except ValidationError as error:
                errores = errores or mensajes_de(error)
        dias, falta = servicio.dias_por_abonar(vendedor)
        transaction.set_rollback(True)
    contexto = {
        "vendedor": vendedor,
        "cuenta": cuenta,
        "campos_devueltos": campos,
        "falta": falta,
        "dias_js": [{"fecha": date_format(c.fecha, "D j b").capitalize(), "falta": debe} for c, debe in dias if debe],
        "valor": datos.get("valor", ""),
        "medio": datos.get("medio") or Recepcion.Medio.EFECTIVO,
        "efectivo": datos.get("efectivo", ""),
        "transferencia": datos.get("transferencia", ""),
        "medios": Recepcion.Medio.choices,
        "errores": errores,
        "volver": volver,
    }
    return render_popup(request, "operacion/abono.html", contexto)


@requiere_permiso("entregas", "anular_abono")
def anular_abono(request, pk):
    abono = get_object_or_404(Abono.objects.select_related("vendedor", "creado_por"), pk=pk)
    volver = volver_seguro(request, request.POST.get("volver") or request.GET.get("volver"), reverse("entregas"))
    errores = []
    if request.method == "POST":
        try:
            servicio.anular_abono(abono, request.POST.get("motivo"), request.user)
            messages.success(request, f"Entrega parcial de {servicio.formato_cop(abono.valor)} anulada.")
            return _ir_a(request, volver)
        except ValidationError as error:
            errores = mensajes_de(error)
    contexto = {
        "abono": abono,
        "motivo": request.POST.get("motivo", ""),
        "largo_motivo": servicio.LARGO_MOTIVO_ANULACION,
        "errores": errores,
        "volver": volver,
    }
    return render_popup(request, "operacion/anular_abono.html", contexto)


@require_POST
@requiere_permiso("entregas", "recibir")
def recibir(request):
    ids = [pk_o_none(valor) for valor in request.POST.getlist("cuentas")]
    cuentas = list(
        CuentaDia.objects.filter(pk__in=[i for i in ids if i], despacho__estado=Despacho.Estado.EN_REPARTO).select_related("despacho__empleado")
    )
    corregida = any(c.reabierta for c in cuentas)
    try:
        if len(cuentas) == 1:
            _guardar_devoluciones_del_post(request, cuentas[0])
        datos = request.POST
        medio = datos.get("medio", "")
        # El valor que se vio en pantalla (vacío sin JavaScript): no es lo que se registra.
        # Puede llegar negativo (créditos por encima de lo vendido): el servicio explica ese caso.
        visto = int(datos["visto"]) if re.fullmatch(r"-?[0-9]{1,12}", datos.get("visto", "")) else None
        efectivo = transferencia = 0
        if medio == Recepcion.Medio.MIXTO:
            efectivo = servicio.leer_pesos(datos.get("efectivo"), "lo recibido en efectivo")
            transferencia = servicio.leer_pesos(datos.get("transferencia"), "lo recibido por transferencia")
        creditos = [pk_o_none(valor) for valor in datos.getlist("cobrar_credito")]
        recepcion = servicio.recibir_cuentas(
            # La ganancia siempre se paga en la entrega (lo que no alcance queda en su saldo).
            cuentas, CuentaDia.ModoComision.PAGAR_HOY, None, medio, request.user,
            efectivo=efectivo, transferencia=transferencia, creditos=creditos, visto=visto
        )
    except ValidationError as error:
        avisar(request, error)
        return render_entregas(request, cierre=request.POST)
    dias = fechas_en_texto(sorted(c.fecha for c in cuentas))
    messages.success(
        request,
        f"Cuenta{'s' if len(cuentas) > 1 else ''} de {recepcion.vendedor} {'corregida' if corregida else 'recibida'}{'s' if len(cuentas) > 1 else ''} ({dias} {cuentas[0].fecha:%m/%Y}). "
        f"Recibido {servicio.formato_cop(recepcion.monto_recibido)}"
        + (f", con {servicio.formato_cop(recepcion.total_creditos_cobrados)} de créditos anteriores" if recepcion.total_creditos_cobrados else "")
        + ".",
    )
    return volver_a(request, cuenta=None, juntos=None)


@requiere_permiso("entregas", "reabrir")
def reabrir_entrega(request, pk):
    """Popup para reabrir una entrega recibida, con el comentario obligatorio. Solo Super admin."""
    cuenta = _cuenta_o_404(pk)
    if not cuenta.recibida:
        messages.error(request, "Esa cuenta no está recibida: no hay nada que reabrir.")
        return redirigir(request, url_entregas(fecha=cuenta.fecha, cuenta=cuenta.pk))
    errores = []
    if request.method == "POST":
        try:
            servicio.reabrir_entrega(cuenta.recepcion, request.POST.get("comentario"), request.user)
            messages.success(request, f"Entrega de {cuenta.empleado} reabierta: corrígela y vuelve a recibirla.")
            return redirigir(request, url_entregas(fecha=cuenta.fecha, cuenta=cuenta.pk))
        except ValidationError as error:
            errores = mensajes_de(error)
    contexto = {
        "recepcion": cuenta.recepcion,
        "comentario": request.POST.get("comentario", ""),
        "largo_comentario": servicio.LARGO_COMENTARIO,
        "errores": errores,
        "volver": url_entregas(fecha=cuenta.fecha, cuenta=cuenta.pk),
        **servicio.al_reabrir(cuenta.recepcion),
    }
    return render_popup(request, "operacion/reabrir_entrega.html", contexto)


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
