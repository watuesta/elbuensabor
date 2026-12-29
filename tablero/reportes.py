"""Reportes: tablas por periodo que se ven en pantalla, se descargan en CSV y se imprimen.

Cada reporte es una función (desde, hasta, hoy) -> Reporte. Los montos salen de las mismas reglas
del Resumen (tablero/kpis.py) y de Entregas, para que los números coincidan en todas partes.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import F, Prefetch
from django.utils import timezone

from core.formato import formato_cop
from core.permisos import puede
from finanzas.models import AbonoCaja, Compra, Gasto, MovimientoCaja, PagoNomina
from finanzas.totales import totales_entre
from operacion import calculos, entregas
from operacion.models import Abono, ComisionMovimiento, Credito, Despacho, DespachoItem, Recepcion, Venta, VentaItem

from . import kpis

TEXTO, PESOS, NUMERO, FECHA = "texto", "pesos", "numero", "fecha"


@dataclass
class Columna:
    titulo: str
    tipo: str = TEXTO


@dataclass
class Reporte:
    titulo: str
    descripcion: str
    columnas: list
    filas: list = field(default_factory=list)
    totales: list | None = None  # una fila más; None donde no aplica
    nota: str = ""
    usa_periodo: bool = True


def _total(filas, indice):
    return sum(fila[indice] or 0 for fila in filas)


def _fila_totales(filas, columnas, etiqueta="Total"):
    """Suma las columnas en pesos y en número; la primera columna lleva la etiqueta."""
    totales = [None] * len(columnas)
    totales[0] = etiqueta
    for i, columna in enumerate(columnas):
        if i and columna.tipo in (PESOS, NUMERO):
            totales[i] = _total(filas, i)
    return totales


# ───────── Ventas ─────────


def ventas_por_dia(desde, hasta, hoy):
    columnas = [Columna("Fecha", FECHA), Columna("Despachos", PESOS), Columna("Ventas genéricas", PESOS),
                Columna("Total vendido", PESOS), Columna("Ganancia vendedores", PESOS)]
    por_dia = {}
    for venta in kpis.ventas_entre(desde, hasta):
        dia = por_dia.setdefault(venta.fecha, [0, 0, 0])
        dia[0 if venta.despacho else 1] += venta.vendido
        dia[2] += venta.comision
    filas = [[fecha, d, g, d + g, c] for fecha, (d, g, c) in sorted(por_dia.items())]
    return Reporte("Ventas por día", "Lo vendido cada día: despachos (entregado − devuelto) y ventas genéricas.",
                   columnas, filas, _fila_totales(filas, columnas))


def ventas_por_vendedor(desde, hasta, hoy):
    columnas = [Columna("Vendedor"), Columna("Entregado", PESOS), Columna("Devuelto", PESOS),
                Columna("Vendido en despachos", PESOS), Columna("Ventas genéricas", PESOS),
                Columna("Total vendido", PESOS), Columna("Ganancia", PESOS)]
    por_vendedor = {}
    for venta in kpis.ventas_entre(desde, hasta):
        datos = por_vendedor.setdefault(venta.vendedor, [0, 0, 0, 0, 0])
        if venta.despacho:
            datos[0] += venta.entregado
            datos[1] += venta.devuelto
            datos[2] += venta.vendido
        else:
            datos[3] += venta.vendido
        datos[4] += venta.comision
    filas = [
        [vendedor.nombre_con_apodo if vendedor else "Ventas directas (sin vendedor)", e, dv, vd, g, vd + g, c]
        for vendedor, (e, dv, vd, g, c) in por_vendedor.items()
    ]
    filas.sort(key=lambda f: -f[5])
    return Reporte("Ventas por vendedor", "Despachos y ventas genéricas de cada repartidor, con su ganancia.",
                   columnas, filas, _fila_totales(filas, columnas))


def ventas_por_producto(desde, hasta, hoy):
    columnas = [Columna("Producto"), Columna("Tipo"), Columna("Cantidad vendida", NUMERO), Columna("Unidad"),
                Columna("Valor vendido", PESOS)]
    por_producto = {}
    items = DespachoItem.objects.filter(
        despacho__fecha__range=(desde, hasta), despacho__estado=Despacho.Estado.EN_REPARTO
    ).select_related("producto")
    for item in items:
        datos = por_producto.setdefault(item.producto, [Decimal(0), 0])
        datos[0] += item.cantidad - item.devuelto
        datos[1] += item.total - calculos.valor_linea(item.devuelto, item.precio_unitario)
    for item in VentaItem.objects.filter(venta__fecha__range=(desde, hasta), venta__activo=True).select_related("producto"):
        datos = por_producto.setdefault(item.producto, [Decimal(0), 0])
        datos[0] += item.cantidad
        datos[1] += item.total
    filas = [
        [producto.nombre, producto.get_tipo_display(), cantidad, producto.unidad_corta, valor]
        for producto, (cantidad, valor) in por_producto.items()
    ]
    filas.sort(key=lambda f: -f[4])
    totales = [None] * len(columnas)
    totales[0], totales[4] = "Total", _total(filas, 4)  # no se suman kilos con unidades
    return Reporte("Ventas por producto", "Cantidad y valor vendidos de cada producto (despachos y ventas genéricas).",
                   columnas, filas, totales)


def despachos(desde, hasta, hoy):
    columnas = [Columna("Fecha", FECHA), Columna("Repartidor"), Columna("Producto"), Columna("Origen"),
                Columna("Cantidad", NUMERO), Columna("Devuelto", NUMERO), Columna("Unidad"),
                Columna("Precio", PESOS), Columna("Entregado", PESOS)]
    items = (
        DespachoItem.objects.filter(despacho__fecha__range=(desde, hasta), despacho__estado=Despacho.Estado.EN_REPARTO)
        .select_related("despacho__empleado", "producto")
        .order_by("despacho__fecha", "despacho__empleado__primer_nombre", "pk")
    )
    filas = [
        [i.despacho.fecha, i.despacho.empleado.nombre_con_apodo, i.producto.nombre, i.get_origen_display(),
         i.cantidad, i.devuelto, i.producto.unidad_corta, i.precio_unitario, i.total]
        for i in items
    ]
    totales = [None] * len(columnas)
    totales[0], totales[8] = "Total", _total(filas, 8)
    return Reporte("Despachos", "Cada producto que salió con un repartidor, con lo que devolvió.", columnas, filas, totales)


def ventas_genericas(desde, hasta, hoy):
    columnas = [Columna("Fecha", FECHA), Columna("Venta"), Columna("Vendedor"), Columna("Cliente"), Columna("Productos"),
                Columna("Medio"), Columna("Registró"), Columna("Total", PESOS), Columna("Ganancia", PESOS)]
    lista = (
        Venta.objects.filter(fecha__range=(desde, hasta), activo=True)
        .select_related("vendedor", "cliente", "creado_por")
        .prefetch_related(Prefetch("items", queryset=VentaItem.objects.select_related("producto")))
        .order_by("fecha", "pk")
    )
    filas = [
        [v.fecha, f"{v.codigo}", v.vendedor.nombre_con_apodo if v.vendedor else "Venta directa",
         v.cliente.nombre_completo if v.cliente else "",
         ", ".join(f"{_cantidad_texto(i.cantidad)} {i.producto.unidad_corta} {i.producto.nombre}" for i in v.items.all()),
         v.get_medio_pago_display(), str(v.creado_por), v.total, v.comision]
        for v in lista
    ]
    return Reporte("Ventas genéricas", "Ventas de contado registradas en Ventas (sin las anuladas).",
                   columnas, filas, _fila_totales(filas, columnas))


def _cantidad_texto(cantidad):
    texto = f"{cantidad.normalize():f}"
    return texto.replace(".", ",")


# ───────── Entregas ─────────


def cuentas_recibidas(desde, hasta, hoy):
    columnas = [Columna("Recibido el", FECHA), Columna("Vendedor"), Columna("Días"), Columna("Vendido", PESOS),
                Columna("Créditos", PESOS), Columna("Ganancia", PESOS),
                Columna("Créditos anteriores cobrados", PESOS), Columna("Parciales antes del cierre", PESOS),
                Columna("Recibido al cerrar", PESOS),
                Columna("Medio"), Columna("Corrección")]
    recepciones = (
        Recepcion.objects.filter(creado_en__date__range=(desde, hasta), reabierta=False)
        .select_related("vendedor")
        .prefetch_related("cuentas__despacho", "cuentas__partes__abono", "reaperturas")
        .order_by("creado_en")
    )
    filas = []
    for r in recepciones:
        cuentas = sorted(r.cuentas.all(), key=lambda c: c.despacho.fecha)
        filas.append([
            timezone.localtime(r.creado_en).date(), r.vendedor.nombre_con_apodo, ", ".join(f"{c.despacho.fecha:%d/%m}" for c in cuentas),
            sum(c.total_vendido or 0 for c in cuentas), sum(c.total_creditos or 0 for c in cuentas),
            sum(c.comision or 0 for c in cuentas),
            r.total_creditos_cobrados, sum(c.abonado for c in cuentas), r.monto_recibido, r.get_medio_pago_display(),
            " · ".join(x.comentario for x in r.reaperturas.all()),
        ])
    return Reporte("Cuentas recibidas", "Cada cierre de cuentas en Entregas. Lo recibido al cerrar incluye los créditos anteriores que el repartidor trajo "
                   "cobrados; las entregas parciales tienen su propio reporte.",
                   columnas, filas, _fila_totales(filas, columnas))


def entregas_parciales(desde, hasta, hoy):
    columnas = [Columna("Recibido el", FECHA), Columna("Vendedor"), Columna("Cubre"), Columna("Valor", PESOS),
                Columna("Medio"), Columna("Registró")]
    abonos = (
        Abono.objects.filter(creado_en__date__range=(desde, hasta), anulado=False)
        .select_related("vendedor", "creado_por")
        .prefetch_related("partes__cuenta__despacho")
        .order_by("creado_en", "pk")
    )
    filas = [
        [
            timezone.localtime(a.creado_en).date(), a.vendedor.nombre_con_apodo,
            ", ".join(f"{p.cuenta.despacho.fecha:%d/%m}" for p in sorted(a.partes.all(), key=lambda p: p.cuenta.despacho.fecha)),
            a.valor, a.get_medio_pago_display(), str(a.creado_por),
        ]
        for a in abonos
    ]
    return Reporte("Entregas parciales", "Dinero adelantado de cuentas en Entregas, por el día en que entró. Las anuladas no salen.",
                   columnas, filas, _fila_totales(filas, columnas))


def creditos_pendientes(desde, hasta, hoy):
    columnas = [Columna("Desde", FECHA), Columna("Cliente"), Columna("Negocio"), Columna("Teléfono"),
                Columna("Vendedor"), Columna("Días", NUMERO), Columna("Detalle"), Columna("Valor", PESOS)]
    creditos = (
        Credito.objects.filter(pagado=False).select_related("cliente", "vendedor")
        .prefetch_related("items__item__producto").order_by("fecha", "pk")
    )
    filas = [
        [c.fecha, c.cliente.nombre_completo, c.cliente.nombre_negocio, c.cliente.telefono, c.vendedor.nombre_con_apodo,
         (hoy - c.fecha).days, c.descripcion, c.valor]
        for c in creditos
    ]
    totales = [None] * len(columnas)
    totales[0], totales[7] = "Total por cobrar", _total(filas, 7)
    return Reporte("Créditos pendientes", "Lo que los clientes deben hoy, de cualquier fecha. Se cobran en Entregas.",
                   columnas, filas, totales, usa_periodo=False)


def comisiones(desde, hasta, hoy):
    columnas = [Columna("Repartidor"), Columna("Causada en el periodo", PESOS), Columna("De cuentas", PESOS),
                Columna("De ventas genéricas", PESOS), Columna("Reversada por anulaciones", PESOS),
                Columna("Pagada en el periodo", PESOS), Columna("Saldo por pagar hoy", PESOS),
                Columna("Pagado de más hoy", PESOS)]
    filas_db = ComisionMovimiento.objects.values(
        "empleado", "empleado__primer_nombre", "empleado__segundo_nombre", "empleado__primer_apellido", "empleado__segundo_apellido",
        "empleado__apodo",
    ).annotate(**entregas.sumas_libro(desde, hasta))
    filas = []
    for f in filas_db:
        nombre = " ".join(filter(None, [f["empleado__primer_nombre"], f["empleado__segundo_nombre"],
                                        f["empleado__primer_apellido"], f["empleado__segundo_apellido"]]))
        if f["empleado__apodo"]:
            nombre = f"{nombre} ({f['empleado__apodo']})"
        valores = [f["de_cuentas"] + f["de_ventas"] - f["reversada"], f["de_cuentas"], f["de_ventas"], f["reversada"],
                   f["pagada"], max(f["saldo"], 0), max(-f["saldo"], 0)]
        if any(valores):
            filas.append([nombre, *valores])
    filas.sort(key=lambda f: -f[6])
    return Reporte("Ganancia de repartidores", "Lo que se les causó, reversó y pagó en el periodo, y lo que se les debe hoy.",
                   columnas, filas, _fila_totales(filas, columnas))


# ───────── Finanzas (solo Admin y Super admin) ─────────

# (etiqueta, clave en kpis.en_numeros, signo en la utilidad)
CONCEPTOS_CAJA = [
    ("Rendimientos de inversiones", "rendimientos", 1),
    ("Pérdidas", "perdidas", -1),
    ("Intereses cobrados", "intereses_cobrados", 1),
    ("Intereses pagados", "intereses_pagados", -1),
    ("Pérdidas recuperadas", "recuperado", 1),
]


def estado_de_resultados(desde, hasta, hoy):
    columnas = [Columna("Concepto"), Columna("Valor", PESOS)]
    ventas = kpis.ventas_entre(desde, hasta)
    numeros = kpis.en_numeros(ventas, desde, hasta)
    de_despachos = sum(v.vendido for v in ventas if v.despacho)
    filas = [
        ["Ventas de despachos", de_despachos],
        ["Ventas genéricas", numeros["ventas"] - de_despachos],
        ["Total ventas", numeros["ventas"]],
        ["Ganancia de vendedores", -numeros["ganancia"]],
        ["Compras", -numeros["compras"]],
        ["Nómina", -numeros["nomina"]],
        ["Gastos", -numeros["gastos"]],
    ]
    filas += [
        [etiqueta, signo * numeros[clave]] for etiqueta, clave, signo in CONCEPTOS_CAJA if numeros[clave]
    ]
    return Reporte("Estado de resultados", "Utilidad estimada = ventas − ganancia vendedores − compras − nómina − gastos, más lo que dejan los movimientos de caja. Lo que resta va en negativo.",
                   columnas, filas, ["Utilidad estimada", numeros["utilidad"]])


def _estado_factura(factura):
    if factura.pagada:
        return f"Pagada el {factura.fecha_pago:%d/%m/%Y}" if factura.fecha_pago and factura.fecha_pago != factura.fecha else "Pagada"
    return f"Por pagar · {factura.texto_vencimiento.lower()}"


def movimientos_finanzas(desde, hasta, hoy):
    columnas = [Columna("Fecha", FECHA), Columna("Tipo"), Columna("Detalle"), Columna("Medio"), Columna("Estado"), Columna("Valor", PESOS)]
    rango = {"fecha__range": (desde, hasta), "activo": True}
    filas = []
    for c in Compra.objects.filter(**rango).select_related("proveedor"):
        filas.append([c.fecha, "Compra", f"{c.proveedor} · {c.detalle}", c.get_medio_pago_display(), _estado_factura(c), c.valor])
    for n in PagoNomina.objects.filter(**rango).select_related("empleado").annotate(neto=F("valor") - F("descuento_anticipos")):
        filas.append([n.fecha, "Nómina", f"{n.empleado} · {n.get_concepto_display()}", n.get_medio_pago_display(), "Pagada", n.neto])
    for g in Gasto.objects.filter(**rango):
        filas.append([g.fecha, "Gasto", f"{g.get_categoria_display()} · {g.detalle}", g.get_medio_pago_display(), _estado_factura(g), g.valor])
    filas.sort(key=lambda f: f[0])
    totales = totales_entre(desde, hasta)
    return Reporte("Compras, nómina y gastos", "Lo que se compró, pagó y gastó en el periodo (por fecha de la factura), pagado o por pagar. La nómina va neta de anticipos descontados.",
                   columnas, filas, _fila_totales(filas, columnas),
                   nota=f"Compras {formato_cop(totales['compras'])} · Nómina {formato_cop(totales['nomina'])} · Gastos {formato_cop(totales['gastos'])}")


def movimientos_caja(desde, hasta, hoy):
    columnas = [Columna("Fecha", FECHA), Columna("Movimiento"), Columna("Tipo"), Columna("Qué pasó"),
                Columna("Destino o persona"), Columna("Medio"), Columna("Valor", PESOS),
                Columna("Capital", PESOS), Columna("Rendimiento o interés", PESOS), Columna("Recuperado", PESOS), Columna("Pérdida", PESOS)]
    rango = {"fecha__range": (desde, hasta), "activo": True}
    filas = [
        [m.fecha, m.codigo, m.get_tipo_display(), "Registro", m.con_quien, m.get_medio_pago_display(), m.valor, None, None, None, None]
        for m in MovimientoCaja.objects.filter(**rango).select_related("empleado")
    ]
    for a in AbonoCaja.objects.filter(movimiento__activo=True, **rango).select_related("movimiento__empleado"):
        m = a.movimiento
        if m.es_ahorro:
            que = "Agregado al ahorro" if a.agregado else "Sacado del ahorro"
            partes = [None, None, None]
        else:
            que = "Devolución" if m.es_colocacion else "Abono"
            partes = [a.capital, a.extra, a.recuperado or None]
        filas.append([a.fecha, m.codigo, m.get_tipo_display(), que, m.con_quien,
                      "Nómina" if a.pago_nomina_id else a.get_medio_pago_display(), a.total, *partes, None])
    cerrados = MovimientoCaja.objects.filter(activo=True, fecha_cierre__range=(desde, hasta), perdida__gt=0)
    for m in cerrados.select_related("empleado"):
        filas.append([m.fecha_cierre, m.codigo, m.get_tipo_display(), "Cierre con pérdida", m.con_quien, "", None, None, None, None, m.perdida])
    filas.sort(key=lambda f: (f[0], f[1]))
    return Reporte("Movimientos de caja", "Lo registrado, devuelto, abonado, ahorrado y cerrado en el periodo. El capital no es ingreso ni gasto.",
                   columnas, filas)


# ───────── Catálogo de reportes ─────────


@dataclass(frozen=True)
class TipoReporte:
    clave: str
    nombre: str
    grupo: str
    funcion: object
    permiso: str = "ver"  # acción de "reportes" en core/permisos.py


REPORTES = [
    TipoReporte("ventas-dia", "Ventas por día", "Ventas", ventas_por_dia),
    TipoReporte("ventas-vendedor", "Ventas por vendedor", "Ventas", ventas_por_vendedor),
    TipoReporte("ventas-producto", "Ventas por producto", "Ventas", ventas_por_producto),
    TipoReporte("ventas-genericas", "Ventas genéricas", "Ventas", ventas_genericas),
    TipoReporte("despachos", "Despachos", "Operación", despachos),
    TipoReporte("cuentas", "Cuentas recibidas", "Operación", cuentas_recibidas),
    TipoReporte("parciales", "Entregas parciales", "Operación", entregas_parciales),
    TipoReporte("creditos", "Créditos pendientes", "Operación", creditos_pendientes),
    TipoReporte("comisiones", "Ganancia de repartidores", "Operación", comisiones),
    TipoReporte("resultados", "Estado de resultados", "Finanzas", estado_de_resultados, "finanzas"),
    TipoReporte("movimientos", "Compras, nómina y gastos", "Finanzas", movimientos_finanzas, "finanzas"),
    TipoReporte("caja", "Movimientos de caja", "Finanzas", movimientos_caja, "finanzas"),
]
POR_CLAVE = {r.clave: r for r in REPORTES}


def disponibles(usuario):
    return [r for r in REPORTES if puede(usuario, "reportes", r.permiso)]
