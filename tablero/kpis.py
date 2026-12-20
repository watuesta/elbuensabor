"""KPIs del Resumen del negocio (tabla de KPIs en docs/diseno/docs/02-reglas-de-negocio.md).

Todo se calcula aquí, en pesos enteros, a partir de despachos, cuentas, créditos y pedidos.
Compras, nómina y gastos salen de Finanzas (finanzas/totales.py).
"""

import math
from dataclasses import dataclass, field
from datetime import timedelta

from django.db.models import Prefetch, Q, Sum
from django.utils.formats import date_format, time_format

from catalogo.models import Producto
from core.festivos import festivos_entre
from finanzas.totales import totales_entre
from operacion import calculos, entregas
from operacion.models import ComisionMovimiento, CuentaDia, Credito, Despacho, DespachoItem, Pedido, Recepcion

PERIODOS = {"hoy": "hoy", "semana": "esta semana", "mes": "este mes"}


def rango_periodo(periodo, hoy):
    """(desde, hasta) del periodo, sin pasar de hoy. La semana empieza el lunes."""
    if periodo == "semana":
        return hoy - timedelta(days=hoy.weekday()), hoy
    if periodo == "mes":
        return hoy.replace(day=1), hoy
    return hoy, hoy


def utilidad_estimada(ventas, ganancia_vendedores, compras, nomina, gastos):
    """Utilidad estimada = ventas − ganancia vendedores − compras − nómina − gastos (confirmada por Will)."""
    return ventas - ganancia_vendedores - compras - nomina - gastos


# ───────── Ventas por despacho ─────────


@dataclass
class VentaDespacho:
    despacho: Despacho
    entregado: int = 0
    devuelto: int = 0
    comision: int = 0
    porcentaje: object = None
    por_tipo: dict = field(default_factory=dict)  # tipo de producto -> vendido
    por_producto: dict = field(default_factory=dict)  # producto -> vendido

    @property
    def vendido(self):
        return calculos.vendido(self.entregado, self.devuelto)


def ventas_entre(desde, hasta):
    """Lo vendido por cada despacho que salió entre dos fechas (vendido = entregado − devuelto)."""
    items = Prefetch("items", queryset=DespachoItem.objects.select_related("producto"))
    despachos = (
        Despacho.objects.filter(fecha__range=(desde, hasta), estado=Despacho.Estado.EN_REPARTO)
        .select_related("empleado", "cuenta")
        .prefetch_related(items)
    )
    ventas = []
    for despacho in despachos:
        venta = VentaDespacho(despacho)
        for item in despacho.items.all():
            devuelto = calculos.valor_linea(item.devuelto, item.precio_unitario)
            venta.entregado += item.total
            venta.devuelto += devuelto
            vendido = item.total - devuelto
            venta.por_tipo[item.producto.tipo] = venta.por_tipo.get(item.producto.tipo, 0) + vendido
            venta.por_producto[item.producto] = venta.por_producto.get(item.producto, 0) + vendido
        cuenta = getattr(despacho, "cuenta", None)
        if cuenta is not None and cuenta.recibida:
            # Lo cerrado vale con su foto: el porcentaje que se aplicó ese día.
            venta.comision, venta.porcentaje = cuenta.comision, cuenta.porcentaje_aplicado
        else:
            venta.porcentaje = despacho.empleado.porcentaje_ganancia
            venta.comision = calculos.comision(venta.vendido, venta.porcentaje)
        ventas.append(venta)
    return ventas


# ───────── Fila de KPIs ─────────


def kpis_periodo(desde, hasta, hoy):
    despachados = Despacho.objects.filter(fecha__range=(desde, hasta), estado=Despacho.Estado.EN_REPARTO)
    despachado = DespachoItem.objects.filter(despacho__in=despachados).aggregate(s=Sum("total"))["s"] or 0

    recepciones = Recepcion.objects.filter(creado_en__date__range=(desde, hasta))
    recibido = recepciones.aggregate(s=Sum("monto_recibido"))["s"] or 0
    medios = set(recepciones.values_list("medio_pago", flat=True))
    cerradas = CuentaDia.objects.filter(recepcion__in=recepciones)

    pendientes = list(entregas.pendientes().select_related("despacho"))
    por_recibir = DespachoItem.objects.filter(despacho__cuenta__in=pendientes).aggregate(s=Sum("total"))["s"] or 0
    mas_vieja = min((c.despacho.fecha for c in pendientes), default=None)

    creditos = Credito.objects.filter(pagado=False)

    # Ganancia de vendedores desde su libro: causada al cerrar cuentas en el periodo y pagada en el
    # periodo (al cerrar con «Pagar hoy» o después, al pagar lo acumulado en Entregas).
    movimientos = ComisionMovimiento.objects.filter(creado_en__date__range=(desde, hasta))
    causada = movimientos.filter(tipo=ComisionMovimiento.Tipo.CAUSADA).aggregate(s=Sum("valor"))["s"] or 0
    pagada = movimientos.filter(tipo=ComisionMovimiento.Tipo.PAGADA).aggregate(s=Sum("valor"))["s"] or 0
    libro = ComisionMovimiento.objects.aggregate(
        causada=Sum("valor", filter=Q(tipo=ComisionMovimiento.Tipo.CAUSADA)),
        pagada=Sum("valor", filter=Q(tipo=ComisionMovimiento.Tipo.PAGADA)),
    )
    return {
        "despachado": despachado,
        "vendedores_en_reparto": despachados.values("empleado").distinct().count(),
        "recibido": recibido,
        "cuentas_cerradas": cerradas.count(),
        "medio_recibido": Recepcion.Medio(medios.pop()).label.lower() if len(medios) == 1 else ("varios medios" if medios else ""),
        "por_recibir": por_recibir,
        "cuentas_por_recibir": len(pendientes),
        "dias_mas_vieja": (hoy - mas_vieja).days if mas_vieja else None,
        "creditos": creditos.aggregate(s=Sum("valor"))["s"] or 0,
        "clientes_con_credito": creditos.values("cliente").distinct().count(),
        "ganancia": causada,
        "ganancia_pagada": pagada,
        "ganancia_por_pagar": (libro["causada"] or 0) - (libro["pagada"] or 0),  # de todos los días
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
        por_dia[venta.despacho.fecha] = por_dia.get(venta.despacho.fecha, 0) + venta.vendido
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


def por_vendedor(ventas):
    pendientes = {}
    for cuenta in entregas.pendientes().select_related("despacho__empleado").prefetch_related("despacho__items"):
        datos = pendientes.setdefault(cuenta.despacho.empleado, {"valor": 0, "dias": 0})
        datos["valor"] += sum(item.total for item in cuenta.despacho.items.all())
        datos["dias"] += 1
    totales = {}
    for venta in ventas:
        totales[venta.despacho.empleado] = totales.get(venta.despacho.empleado, 0) + venta.vendido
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
    return sorted(filas, key=lambda f: (-f["vendido"], -f["por_recibir"], f["empleado"].nombre_completo))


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
    entregado = sum(v.entregado for v in ventas)
    devuelto = sum(v.devuelto for v in ventas)
    return {
        "tipos": sorted(tipos, key=lambda t: t["clave"]),  # AREPAS antes que MASA
        "total": total,
        "devoluciones": round(devuelto * 1000 / entregado) / 10 if entregado else 0,
        "mas_vendido": max(por_producto, key=por_producto.get) if por_producto else None,
    }


def en_numeros(ventas, desde, hasta):
    ventas_total = sum(v.vendido for v in ventas)
    ganancia = sum(v.comision for v in ventas)
    porcentajes = {v.porcentaje for v in ventas}
    finanzas = totales_entre(desde, hasta)
    compras, nomina, gastos = finanzas["compras"], finanzas["nomina"], finanzas["gastos"]
    return {
        "ventas": ventas_total,
        "ganancia": ganancia,
        "porcentaje": porcentajes.pop() if len(porcentajes) == 1 else None,
        "compras": compras,
        "nomina": nomina,
        "gastos": gastos,
        "utilidad": utilidad_estimada(ventas_total, ganancia, compras, nomina, gastos),
    }


# ───────── Para atender y próximos pedidos ─────────


@dataclass
class Alerta:
    nivel: str  # "critica" o "aviso"
    titulo: str
    detalle: str
    url: str = ""


def para_atender(hoy, urls):
    """Lo que necesita atención, cada cosa con el enlace a la vista donde se resuelve."""
    from core.formato import formato_cop

    alertas = []
    pendientes = {}
    for cuenta in entregas.pendientes().select_related("despacho__empleado").prefetch_related("despacho__items"):
        datos = pendientes.setdefault(cuenta.despacho.empleado, {"dias": 0, "valor": 0})
        datos["dias"] += 1
        datos["valor"] += sum(item.total for item in cuenta.despacho.items.all())
    for empleado, datos in sorted(pendientes.items(), key=lambda par: -par[1]["dias"]):
        if datos["dias"] >= 2:
            alertas.append(Alerta(
                "critica", f"{empleado.nombre_pila} lleva {datos['dias']} días sin entregar cuentas",
                f"{formato_cop(datos['valor'])} por recibir", urls["juntos"](empleado),
            ))
    for credito in Credito.objects.filter(pagado=False).select_related("cliente", "cuenta__despacho").order_by("fecha")[:3]:
        alertas.append(Alerta(
            "critica", f"Crédito de {credito.cliente.nombre_completo} sin pagar",
            f"{formato_cop(credito.valor)} · desde el {date_format(credito.fecha, 'j b')}", urls["credito"](credito),
        ))
    manana = hoy + timedelta(days=1)
    for pedido in Pedido.objects.filter(fecha_entrega=manana, estado=Pedido.Estado.ACTIVO).select_related("producto", "empleado"):
        alertas.append(Alerta(
            "aviso", f"Pedido #{pedido.pk} para mañana sin entregar al empleado",
            f"{pedido.producto.nombre} · {pedido.empleado.nombre_pila} · {time_format(pedido.hora_entrega, 'g:i a')}",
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


def resumen(periodo, hoy, urls):
    desde, hasta = rango_periodo(periodo, hoy)
    rango = rango_periodo("semana" if periodo == "semana" else "mes", hoy)
    ventas = ventas_entre(*rango)
    return {
        "periodo": periodo,
        "periodo_texto": PERIODOS[periodo],
        "rango": rango,
        "kpis": kpis_periodo(desde, hasta, hoy),
        "grafica": barras_por_dia(ventas, rango[0], rango[1], hoy),
        "numeros": en_numeros(ventas, *rango),
        "vendedores": por_vendedor(ventas),
        "que_se_vende": que_se_vende(ventas),
        "alertas": para_atender(hoy, urls),
        "proximos": proximos_pedidos(hoy),
    }
