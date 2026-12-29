"""KPIs del Resumen del negocio (tabla «Cifras del Resumen» del README).

Todo se calcula aquí, en pesos enteros, a partir de despachos, cuentas, créditos y pedidos.
Compras, nómina y gastos salen de Finanzas (finanzas/totales.py).
"""

import math
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import timedelta

from django.db.models import Prefetch, Sum
from django.utils.formats import date_format, time_format

from catalogo.models import Producto
from core.festivos import festivos_entre
from finanzas.caja import avisos_de_cuotas, saldos_caja, totales_caja
from finanzas.totales import DIAS_AVISO, facturas_por_pagar, nombre_factura, pendientes_de_pago, totales_entre
from operacion import calculos, entregas
from operacion.models import Abono, AbonoDia, ComisionMovimiento, CuentaDia, Credito, Despacho, DespachoItem, Pedido, Recepcion, Venta, VentaItem

PERIODOS = {"hoy": "hoy", "semana": "esta semana", "mes": "este mes"}


def rango_periodo(periodo, hoy):
    """(desde, hasta) del periodo, sin pasar de hoy. La semana empieza el lunes."""
    if periodo == "semana":
        return hoy - timedelta(days=hoy.weekday()), hoy
    if periodo == "mes":
        return hoy.replace(day=1), hoy
    return hoy, hoy


def utilidad_estimada(ventas, ganancia_vendedores, compras, nomina, gastos, rendimientos=0, perdidas=0,
                      intereses_cobrados=0, intereses_pagados=0, recuperado=0):
    """Ventas − ganancia vendedores − compras − nómina − gastos, más lo que dejan los movimientos de caja:
    rendimientos − pérdidas + intereses cobrados − intereses pagados + pérdidas recuperadas. El capital no cuenta.
    """
    operacion = ventas - ganancia_vendedores - compras - nomina - gastos
    return operacion + rendimientos - perdidas + intereses_cobrados - intereses_pagados + recuperado


# ───────── Ventas del rango: despachos y ventas genéricas ─────────


@dataclass
class VentaPeriodo:
    """Lo vendido por un despacho (entregado − devuelto) o por una venta genérica (su total)."""

    fecha: object
    vendedor: object = None  # Empleado; None en una venta directa
    despacho: object = None
    venta: object = None
    entregado: int = 0
    devuelto: int = 0
    comision: int = 0
    porcentaje: object = None
    por_tipo: dict = field(default_factory=dict)  # tipo de producto -> vendido
    por_producto: dict = field(default_factory=dict)  # producto -> vendido

    @property
    def vendido(self):
        return calculos.vendido(self.entregado, self.devuelto)

    def sumar(self, producto, vendido):
        self.por_tipo[producto.tipo] = self.por_tipo.get(producto.tipo, 0) + vendido
        self.por_producto[producto] = self.por_producto.get(producto, 0) + vendido


def ventas_entre(desde, hasta):
    """Lo vendido entre dos fechas: cada despacho que salió y cada venta genérica activa."""
    items = Prefetch("items", queryset=DespachoItem.objects.select_related("producto"))
    despachos = (
        Despacho.objects.filter(fecha__range=(desde, hasta), estado=Despacho.Estado.EN_REPARTO)
        .select_related("empleado", "cuenta")
        .prefetch_related(items)
    )
    ventas = []
    for despacho in despachos:
        venta = VentaPeriodo(despacho.fecha, despacho.empleado, despacho=despacho)
        for item in despacho.items.all():
            devuelto = calculos.valor_linea(item.devuelto, item.precio_unitario)
            venta.entregado += item.total
            venta.devuelto += devuelto
            venta.sumar(item.producto, item.total - devuelto)
        cuenta = getattr(despacho, "cuenta", None)
        if cuenta is not None and cuenta.recibida:
            # Lo cerrado vale con su foto: el porcentaje que se aplicó ese día.
            venta.comision, venta.porcentaje = cuenta.comision, cuenta.porcentaje_aplicado
        else:
            reabierta = cuenta is not None and cuenta.reabierta  # conserva el porcentaje que ya se le aplicó
            venta.porcentaje = cuenta.porcentaje_aplicado if reabierta else despacho.empleado.porcentaje_ganancia
            venta.comision = calculos.comision(venta.vendido, venta.porcentaje)
        ventas.append(venta)
    genericas = (
        Venta.objects.filter(fecha__range=(desde, hasta), activo=True)
        .select_related("vendedor")
        .prefetch_related(Prefetch("items", queryset=VentaItem.objects.select_related("producto")))
    )
    for generica in genericas:
        venta = VentaPeriodo(
            generica.fecha, generica.vendedor, venta=generica, entregado=generica.total,
            comision=generica.comision, porcentaje=generica.porcentaje_aplicado,
        )
        for item in generica.items.all():
            venta.sumar(item.producto, item.total)
        ventas.append(venta)
    return ventas


# ───────── Fila de KPIs ─────────


def kpis_periodo(desde, hasta, hoy):
    despachados = Despacho.objects.filter(fecha__range=(desde, hasta), estado=Despacho.Estado.EN_REPARTO)
    despachado = DespachoItem.objects.filter(despacho__in=despachados).aggregate(s=Sum("total"))["s"] or 0

    # Una entrega reabierta no cuenta hasta que se reciba otra vez (y entonces, en su fecha original).
    recepciones = Recepcion.objects.filter(creado_en__date__range=(desde, hasta), reabierta=False)
    # Las ventas genéricas son de contado: su dinero llega el día de la venta.
    genericas = Venta.objects.filter(fecha__range=(desde, hasta), activo=True)
    # Las entregas parciales cuentan el día que entran; la recepción guarda solo lo que se recibió al cerrar.
    parciales = Abono.objects.filter(creado_en__date__range=(desde, hasta), anulado=False)
    recibido = (
        (recepciones.aggregate(s=Sum("monto_recibido"))["s"] or 0)
        + (parciales.aggregate(s=Sum("valor"))["s"] or 0)
        + (genericas.aggregate(s=Sum("total"))["s"] or 0)
    )
    con_dinero = (recepciones.exclude(monto_recibido=0), parciales, genericas)  # un cierre en $0 no usó ningún medio
    medios = {m for qs in con_dinero for m in qs.values_list("medio_pago", flat=True)}
    cerradas = CuentaDia.objects.filter(recepcion__in=recepciones)

    pendientes = list(entregas.pendientes().select_related("despacho"))
    despachado_sin_cerrar = DespachoItem.objects.filter(despacho__cuenta__in=pendientes).aggregate(s=Sum("total"))["s"] or 0
    abonado = AbonoDia.objects.filter(cuenta__in=pendientes, abono__anulado=False).aggregate(s=Sum("valor"))["s"] or 0
    por_recibir = max(0, despachado_sin_cerrar - abonado)
    mas_vieja = min((c.despacho.fecha for c in pendientes), default=None)

    creditos = Credito.objects.filter(pagado=False)

    # Ganancia de vendedores desde su libro (operacion/entregas.py::sumas_libro): causada al cerrar
    # cuentas y por ventas genéricas del periodo, menos lo reversado al anular; y lo pagado.
    libro = ComisionMovimiento.objects.aggregate(**entregas.sumas_libro(desde, hasta))
    por_pagar, de_mas = entregas.saldos_de_vendedores()
    return {
        "despachado": despachado,
        "vendedores_en_reparto": despachados.values("empleado").distinct().count(),
        "recibido": recibido,
        "cuentas_cerradas": cerradas.count(),
        "ventas_genericas": genericas.count(),
        "entregas_parciales": parciales.count(),
        "medio_recibido": Recepcion.Medio(medios.pop()).label.lower() if len(medios) == 1 else ("varios medios" if medios else ""),
        "por_recibir": por_recibir,
        "cuentas_por_recibir": len(pendientes),
        "dias_mas_vieja": (hoy - mas_vieja).days if mas_vieja else None,
        "creditos": creditos.aggregate(s=Sum("valor"))["s"] or 0,
        "clientes_con_credito": creditos.values("cliente").distinct().count(),
        "ganancia": libro["de_cuentas"] + libro["de_ventas"] - libro["reversada"],
        "ganancia_pagada": libro["pagada"],
        "ganancia_por_pagar": por_pagar,  # de todos los días
        "ganancia_de_mas": de_mas,
    }


# ───────── Secciones del rango (mes o semana) ─────────


def escala(maximo):
    """Paso «redondo» para las líneas guía de la gráfica: 1, 2 o 5 × 10ⁿ, con 2 a 4 líneas."""
    if maximo <= 0:
        return 0
    base = 10 ** math.floor(math.log10(maximo))
    for multiplo in (1, 2, 5, 10):
        if maximo / (multiplo * base) <= 4:
            return multiplo * base
    return 10 * base


def etiqueta_corta(valor):
    if valor >= 1_000_000:
        return f"{valor / 1_000_000:g}M".replace(".", ",")
    return f"{valor // 1000}k"


def barras_por_dia(ventas, desde, hasta, hoy):
    por_dia = {}
    for venta in ventas:
        por_dia[venta.fecha] = por_dia.get(venta.fecha, 0) + venta.vendido
    festivos = festivos_entre(desde, hasta)
    dias = [desde + timedelta(days=n) for n in range((hasta - desde).days + 1)]
    maximo = max(por_dia.values(), default=0)
    paso = escala(maximo)
    tope = max(maximo, paso * math.ceil(maximo / paso)) if paso else 0
    barras = [
        {
            "fecha": dia,
            "valor": por_dia.get(dia, 0),
            "alto": round(por_dia.get(dia, 0) * 100 / tope, 1) if tope else 0,
            "es_hoy": dia == hoy,
            "festivo": festivos.get(dia),
        }
        for dia in dias
    ]
    guias = [{"valor": v, "texto": etiqueta_corta(v), "alto": round(v * 100 / tope, 1)} for v in range(paso, tope + 1, paso)] if paso else []
    total = sum(por_dia.values())
    return {"barras": barras, "guias": guias, "promedio": round(total / len(dias)) if dias else 0, "festivos": festivos}


def por_entregar(cuenta):
    """Lo despachado de una cuenta sin recibir, menos lo que ya entregó en parciales."""
    return max(0, sum(item.total for item in cuenta.despacho.items.all()) - cuenta.abonado)


def por_vendedor(ventas, con_pendientes=True):
    """Ventas por vendedor. Con `con_pendientes`, además lo que cada uno debe hoy."""
    pendientes = {}
    cuentas = entregas.pendientes() if con_pendientes else CuentaDia.objects.none()
    for cuenta in cuentas.select_related("despacho__empleado").prefetch_related("despacho__items", "partes__abono"):
        datos = pendientes.setdefault(cuenta.despacho.empleado, {"valor": 0, "dias": 0})
        datos["valor"] += por_entregar(cuenta)
        datos["dias"] += 1
    totales = {}
    for venta in ventas:
        totales[venta.vendedor] = totales.get(venta.vendedor, 0) + venta.vendido  # None: ventas directas
    maximo = max(totales.values(), default=0)
    # También quien debe cuentas aunque no tenga ventas en el rango (p. ej. días del mes pasado).
    filas = [
        {
            "empleado": empleado,
            "vendido": totales.get(empleado, 0),
            "ancho": round(totales.get(empleado, 0) * 100 / maximo, 1) if maximo else 0,
            "por_recibir": pendientes.get(empleado, {}).get("valor", 0),
            "dias_por_recibir": pendientes.get(empleado, {}).get("dias", 0),
        }
        for empleado in set(totales) | set(pendientes)
    ]
    return sorted(filas, key=lambda f: (-f["vendido"], -f["por_recibir"], f["empleado"].nombre_completo if f["empleado"] else ""))


MAS_VENDIDOS = 3


def que_se_vende(ventas):
    por_tipo, por_producto = {}, {}
    for venta in ventas:
        for tipo, valor in venta.por_tipo.items():
            por_tipo[tipo] = por_tipo.get(tipo, 0) + valor
        for producto, valor in venta.por_producto.items():
            por_producto[producto] = por_producto.get(producto, 0) + valor
    total = sum(por_tipo.values())
    tipos = [
        {
            "tipo": etiqueta,
            "clave": tipo,
            "valor": por_tipo.get(tipo, 0),
            "porcentaje": round(por_tipo.get(tipo, 0) * 100 / total) if total else 0,
        }
        for tipo, etiqueta in Producto.Tipo.choices
    ]
    # Las devoluciones se miden sobre lo despachado: una venta genérica no se devuelve.
    entregado = sum(v.entregado for v in ventas if v.despacho)
    devuelto = sum(v.devuelto for v in ventas if v.despacho)
    return {
        "tipos": sorted(tipos, key=lambda t: t["clave"]),  # AREPAS antes que MASA
        "total": total,
        "devoluciones": round(devuelto * 1000 / entregado) / 10 if entregado else 0,
        # Los que más dinero venden; en empate, por nombre.
        "mas_vendidos": [
            {"producto": producto, "valor": valor, "porcentaje": round(valor * 100 / total)}
            for producto, valor in sorted(por_producto.items(), key=lambda par: (-par[1], par[0].nombre))
            if valor > 0
        ][:MAS_VENDIDOS],
    }


def en_numeros(ventas, desde, hasta):
    ventas_total = sum(v.vendido for v in ventas)
    ganancia = sum(v.comision for v in ventas)
    porcentajes = {v.porcentaje for v in ventas if v.vendedor is not None}
    finanzas = totales_entre(desde, hasta)
    compras, nomina, gastos = finanzas["compras"], finanzas["nomina"], finanzas["gastos"]
    movimientos = totales_caja(desde, hasta)
    return {
        **movimientos,
        "ventas": ventas_total,
        "ganancia": ganancia,
        "porcentaje": porcentajes.pop() if len(porcentajes) == 1 else None,
        "compras": compras,
        "nomina": nomina,
        "gastos": gastos,
        "utilidad": utilidad_estimada(ventas_total, ganancia, compras, nomina, gastos, **movimientos),
    }


# ───────── Para atender y próximos pedidos ─────────


@dataclass
class Alerta:
    nivel: str  # "critica" o "aviso"
    titulo: str
    detalle: str
    url: str = ""


def alerta_de_cuota(aviso, urls):
    """«Pagar cuota 2 de 6 a Banco X: vence en 3 días», con su capital e interés."""
    from core.formato import formato_cop

    movimiento, cuotas = aviso["movimiento"], aviso["cuotas"]
    pagar = movimiento.tipo == movimiento.Tipo.PRESTAMO_RECIBIDO
    quien = movimiento.con_quien
    if len(cuotas) > 1:
        titulo = f"{'Pagar' if pagar else 'Cobrar'} {len(cuotas)} cuotas vencidas a {quien}"
    else:
        cuota, dias = cuotas[0], cuotas[0].dias
        if dias < 0:
            cuando = f"vencida hace {-dias} día{'s' if dias < -1 else ''}"
        else:
            cuando = "vence hoy" if dias == 0 else "vence mañana" if dias == 1 else f"vence en {dias} días"
        titulo = f"{'Pagar' if pagar else 'Cobrar'} cuota {cuota.numero} de {aviso['de']} a {quien}: {cuando}"
    total = aviso["capital"] + aviso["interes"]
    return Alerta(
        "critica" if aviso["vencida"] else "aviso", titulo,
        f"{formato_cop(total)} · capital {formato_cop(aviso['capital'])} + interés {formato_cop(aviso['interes'])}",
        urls["movimiento"](movimiento),
    )


def para_atender(hoy, urls):
    """Lo que necesita atención, cada cosa con el enlace a la vista donde se resuelve."""
    from core.formato import formato_cop

    alertas = []
    pendientes = {}
    # Una entrega reabierta no es un repartidor que no ha entregado.
    sin_entregar = entregas.pendientes().filter(recepcion__isnull=True).select_related("despacho__empleado")
    for cuenta in sin_entregar.prefetch_related("despacho__items", "partes__abono"):
        datos = pendientes.setdefault(cuenta.despacho.empleado, {"dias": 0, "valor": 0})
        datos["dias"] += 1
        datos["valor"] += por_entregar(cuenta)
    for empleado, datos in sorted(pendientes.items(), key=lambda par: -par[1]["dias"]):
        if datos["dias"] >= 2:
            quien = f"{empleado.nombre_pila} ({empleado.apodo})" if empleado.apodo else empleado.nombre_pila
            alertas.append(Alerta(
                "critica", f"{quien} lleva {datos['dias']} días sin entregar cuentas",
                f"{formato_cop(datos['valor'])} por recibir", urls["juntos"](empleado),
            ))
    for credito in Credito.objects.filter(pagado=False).select_related("cliente", "cuenta__despacho").order_by("fecha")[:3]:
        alertas.append(Alerta(
            "critica", f"Crédito de {credito.cliente.nombre_completo} sin pagar",
            f"{formato_cop(credito.valor)} · desde el {date_format(credito.fecha, 'j b')}", urls["credito"](credito),
        ))
    for factura in pendientes_de_pago():
        if factura.fecha_limite is None or factura.fecha_limite > hoy + timedelta(days=DIAS_AVISO):
            continue
        vencida = factura.fecha_limite < hoy
        alertas.append(Alerta(
            "critica" if vencida else "aviso",
            f"{factura._meta.verbose_name.capitalize()} de {nombre_factura(factura)}: {factura.texto_vencimiento.lower()}",
            f"{formato_cop(factura.valor)} por pagar · {factura.detalle}", urls["factura"](factura),
        ))
    for aviso in avisos_de_cuotas(hoy):
        alertas.append(alerta_de_cuota(aviso, urls))
    manana = hoy + timedelta(days=1)
    for pedido in Pedido.objects.filter(fecha_entrega=manana, estado=Pedido.Estado.ACTIVO).select_related("producto", "empleado"):
        alertas.append(Alerta(
            "aviso", f"Pedido {pedido.codigo} para mañana sin asignar al repartidor",
            f"{pedido.producto.nombre} · {pedido.empleado.nombre_pila if pedido.empleado else 'Sin repartidor'} · {time_format(pedido.hora_entrega, 'g:i a')}",
            urls["calendario"],
        ))
    for fecha, nombre in festivos_entre(hoy, hoy + timedelta(days=7)).items():
        alertas.append(Alerta("aviso", f"{date_format(fecha, 'l j b').capitalize()} es festivo ({nombre})", "Revisa los pedidos de esa semana", urls["calendario"]))
    for producto in Producto.objects.filter(activo=True, costo_unitario__isnull=True):
        alertas.append(Alerta("aviso", f"{producto.nombre} no tiene costo", "Complétalo en Productos", urls["productos"]))
    return alertas


def proximos_pedidos(hoy, limite=5):
    """Próximos pedidos activos del calendario mezclados con los festivos de las próximas 2 semanas."""
    pedidos = list(
        Pedido.objects.filter(fecha_entrega__gte=hoy, estado=Pedido.Estado.ACTIVO)
        .select_related("producto", "cliente", "empleado")
        .order_by("fecha_entrega", "hora_entrega")[:limite]
    )
    eventos = [{"fecha": p.fecha_entrega, "pedido": p} for p in pedidos]
    festivos = festivos_entre(hoy, hoy + timedelta(days=14))
    con_pedido = set(
        Pedido.objects.filter(fecha_entrega__in=festivos, estado=Pedido.Estado.ACTIVO).values_list("fecha_entrega", flat=True)
    )
    for fecha, nombre in festivos.items():
        eventos.append({"fecha": fecha, "festivo": nombre, "sin_pedidos": fecha not in con_pedido})
    return sorted(eventos, key=lambda e: (e["fecha"], "pedido" not in e))[:limite + 2]


# ───────── Todo junto ─────────


def resumen(periodo, hoy, urls, mes=None):
    """Todo lo que muestra el Resumen.

    `mes` es el primer día de un mes ya terminado: se ve completo y sin lo que siempre es «a hoy»
    (alertas, facturas por pagar, próximos pedidos y deudas de los vendedores).
    """
    if mes:
        periodo, texto = "mes", f"en {date_format(mes, 'F').lower()}"
        desde, hasta = rango = mes, mes.replace(day=monthrange(mes.year, mes.month)[1])
    else:
        texto = PERIODOS[periodo]
        desde, hasta = rango_periodo(periodo, hoy)
        rango = rango_periodo("semana" if periodo == "semana" else "mes", hoy)
    ventas = ventas_entre(*rango)
    contexto = {
        "periodo": periodo,
        "periodo_texto": texto,
        "mes_pasado": mes is not None,
        "rango": rango,
        "kpis": kpis_periodo(desde, hasta, hoy),
        "grafica": barras_por_dia(ventas, rango[0], rango[1], hoy),
        "numeros": en_numeros(ventas, *rango),
        "vendedores": por_vendedor(ventas, con_pendientes=mes is None),
        "que_se_vende": que_se_vende(ventas),
    }
    if mes is None:
        contexto.update({
            "alertas": para_atender(hoy, urls),
            "proximos": proximos_pedidos(hoy),
            "facturas": facturas_por_pagar(hoy),
            "caja": saldos_caja(),
        })
    return contexto
