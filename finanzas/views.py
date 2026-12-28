"""Finanzas (propuesta aprobada): Compras, Nómina, Gastos y Proveedores. Solo Admin y Super admin."""

from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, F, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.busqueda import filtrar_por_texto
from core.catalogo import CatalogoView, vista_eliminar
from core.codigos import buscar_codigo
from core.formato import formato_cop
from core.permisos import requiere_permiso
from core.popups import redirigir, render_popup, volver_seguro
from operacion.views_calendario import leer_mes, mover_mes
from personas.models import Empleado

from . import caja, servicios, totales
from .forms import CompraForm, GastoForm, PagoFacturaForm, PagoNominaForm, ProveedorForm, ProveedorRapidoForm
from .models import Compra, Factura, Gasto, MovimientoCaja, PagoNomina, Proveedor


MAX_SUGERENCIAS = 10
DIAS_AVISO = timedelta(days=totales.DIAS_AVISO)  # «vence pronto»


def barras(filas):
    """[(etiqueta, valor)] -> filas con el ancho de la barra relativo al mayor."""
    filas = [(etiqueta, valor) for etiqueta, valor in filas if valor]
    maximo = max((v for _, v in filas), default=0)
    return [{"etiqueta": e, "valor": v, "ancho": round(v * 100 / maximo, 1) if maximo else 0} for e, v in filas]


class MovimientosView(CatalogoView):
    """Lista del mes elegido (?mes=AAAA-MM) con una columna de resumen (barras) a la derecha."""

    titulo_mes = ""  # "Compras de", "Gastos de"…

    def mes(self):
        return leer_mes(self.request.GET.get("mes"))

    def url_volver(self, objeto):
        mes = objeto.fecha if objeto else self.mes()
        return f"{reverse(self.url_lista)}?mes={mes:%Y-%m}"

    def del_mes(self):
        primero = self.mes()
        return self.modelo.objects.filter(activo=True, fecha__year=primero.year, fecha__month=primero.month)

    def solo_por_pagar(self):
        """?estado=por_pagar: las facturas sin pagar de todos los meses, la que vence primero arriba."""
        return issubclass(self.modelo, Factura) and self.request.GET.get("estado") == "por_pagar"

    def en_pantalla(self, qs):
        """Lo que abarca la lista: el mes elegido o, con ese filtro, lo que está por pagar.

        Un registro buscado por su código sale aunque sea de otro mes.
        """
        if self.solo_por_pagar():
            return qs.filter(pagada=False)
        primero = self.mes()
        pk, _ = buscar_codigo(self.modelo, self.texto_busqueda())
        return qs.filter(Q(fecha__year=primero.year, fecha__month=primero.month) | Q(pk=pk))

    def get_queryset(self):
        qs = self.en_pantalla(super().get_queryset())
        if self.solo_por_pagar():
            return qs.order_by(F("fecha_limite").asc(nulls_last=True), "fecha", "pk")
        return qs

    # Autocompletar del buscador: ?sugerencias=1&q=… Solo sugiere lo que hay en la lista en pantalla.

    def get(self, request, pk=None):
        if pk is None and "sugerencias" in request.GET:
            return JsonResponse({"resultados": self.resultados_sugeridos()})
        return super().get(request, pk)

    def resultados_sugeridos(self):
        texto = self.texto_busqueda()
        pk, resto = buscar_codigo(self.modelo, texto)
        registro = self.en_pantalla(self.modelo.objects.filter(activo=True)).filter(pk=pk).first() if pk else None
        resultados = [self.por_codigo(registro)] if registro else []
        if registro is None or resto == texto:  # sin guion también puede ser parte de un texto
            resultados += self.sugerencias()
        if not resultados:
            # Coincide por la nota o por varios campos a la vez: se sugieren los registros que verá en la lista.
            resultados = [self.por_codigo(r) for r in self.get_queryset()[:MAX_SUGERENCIAS]]
        return [{"id": n, **resultado} for n, resultado in enumerate(resultados[:MAX_SUGERENCIAS])]

    def sugerencias(self):
        """[{texto, detalle, …}] de esta vista para lo escrito, sin repetir."""
        raise NotImplementedError

    def por_codigo(self, registro):
        nota = f" · {registro.nota}" if registro.nota else ""
        return {"texto": registro.codigo, "detalle": self.describir(registro) + nota}

    def describir(self, registro):
        """Qué es un registro que se sugiere por su código."""
        return f"{registro.detalle} · {formato_cop(registro.valor)}"

    def coincidencias(self, *campos):
        """Los registros en pantalla que tienen lo escrito en esos campos.

        Sin el que se buscó por su código: ya se sugiere, y si es de otro mes su texto no lo encontraría.
        """
        pk, _ = buscar_codigo(self.modelo, self.texto_busqueda())
        qs = self.en_pantalla(self.modelo.objects.filter(activo=True)).exclude(pk=pk)
        return filtrar_por_texto(qs, self.texto_busqueda(), campos)

    def despues_de_guardar(self, objeto, creado):
        return redirigir(self.request, f"{reverse(self.url_lista)}?mes={objeto.fecha:%Y-%m}")

    def contexto_extra(self):
        primero = self.mes()
        del_mes = self.del_mes()
        consulta = "?estado=por_pagar" if self.solo_por_pagar() else f"?mes={primero:%Y-%m}"
        return {
            "mes": primero,
            "mes_anterior": mover_mes(primero, -1),
            "mes_siguiente": mover_mes(primero, 1),
            "total_mes": self.total(del_mes),
            "total_lista": self.total(self.get_queryset()),  # con la búsqueda aplicada
            "registros_mes": del_mes.count(),
            "con_lateral": True,
            "consulta_lista": consulta,
            "url_busqueda": f"{reverse(self.url_lista)}{consulta}&sugerencias=1",
            "solo_por_pagar": self.solo_por_pagar(),
            **(por_pagar(self.modelo) if issubclass(self.modelo, Factura) else {}),
        }

    def total(self, qs):
        return qs.aggregate(s=Sum("valor"))["s"] or 0


def por_pagar(modelo, hoy=None):
    """Totales de las facturas sin pagar (de todos los meses) de Compras o Gastos."""
    hoy = hoy or timezone.localdate()
    pendientes = modelo.objects.filter(activo=True, pagada=False)
    sumas = pendientes.aggregate(
        total=Sum("valor"), n=Count("pk"),
        vencidas=Count("pk", filter=Q(fecha_limite__lt=hoy)),
        pronto=Count("pk", filter=Q(fecha_limite__gte=hoy, fecha_limite__lte=hoy + DIAS_AVISO)),
    )
    return {"por_pagar_total": sumas["total"] or 0, "por_pagar_n": sumas["n"], "vencidas_n": sumas["vencidas"], "pronto_n": sumas["pronto"]}


class ComprasView(MovimientosView):
    vista = "compras"
    modelo = Compra
    form_class = CompraForm
    plantilla = "finanzas/compras.html"
    plantilla_form = "finanzas/compra_form.html"
    campos_busqueda = ("proveedor__nombre", "detalle", "nota")
    url_lista, url_editar, url_eliminar = "compras", "compra_editar", "compra_eliminar"
    singular = "compra"
    texto_nuevo = "Nueva compra"
    etiqueta_buscar = "Buscar proveedor o insumo…"

    def get_queryset(self):
        return super().get_queryset().select_related("proveedor")

    def sugerencias(self):
        proveedores = self.coincidencias("proveedor__nombre").order_by("proveedor__nombre").values_list("proveedor__nombre", flat=True)
        detalles = self.coincidencias("detalle").order_by("detalle").values_list("detalle", flat=True)
        return [{"texto": nombre, "detalle": "Proveedor"} for nombre in proveedores.distinct()] + [
            {"texto": detalle, "detalle": "Qué se compró"} for detalle in detalles.distinct()
        ]

    def describir(self, registro):
        return f"{registro.proveedor} · {super().describir(registro)}"

    def contexto_extra(self):
        contexto = super().contexto_extra()
        por_proveedor = list(self.del_mes().values("proveedor").annotate(total=Sum("valor")).order_by("-total"))
        nombres = dict(Proveedor.objects.filter(pk__in=[f["proveedor"] for f in por_proveedor]).values_list("pk", "nombre"))
        principal = por_proveedor[0] if por_proveedor else None
        contexto.update({
            "por_proveedor": barras([(nombres[f["proveedor"]], f["total"]) for f in por_proveedor]),
            "principal": {"nombre": nombres[principal["proveedor"]], "total": principal["total"]} if principal else None,
            "promedio": contexto["total_mes"] // contexto["registros_mes"] if contexto["registros_mes"] else 0,
        })
        return contexto

    def contexto_form(self, form):
        return {"proveedor_sel": elegido(form, "proveedor")}


class GastosView(MovimientosView):
    vista = "gastos"
    modelo = Gasto
    form_class = GastoForm
    plantilla = "finanzas/gastos.html"
    plantilla_form = "finanzas/gasto_form.html"
    campos_busqueda = ("detalle", "nota")
    url_lista, url_editar, url_eliminar = "gastos", "gasto_editar", "gasto_eliminar"
    singular = "gasto"
    etiqueta_buscar = "Buscar gasto…"

    def sugerencias(self):
        nombres = dict(Gasto.Categoria.choices)
        # Un mismo detalle en dos categorías se sugiere una vez.
        detalles = dict(self.coincidencias("detalle").order_by("detalle", "-categoria").values_list("detalle", "categoria"))
        return [{"texto": detalle, "detalle": nombres[categoria]} for detalle, categoria in detalles.items()]

    def contexto_extra(self):
        contexto = super().contexto_extra()
        nombres = dict(Gasto.Categoria.choices)
        por_categoria = list(self.del_mes().values("categoria").annotate(total=Sum("valor")).order_by("-total"))
        total = contexto["total_mes"]
        mayor = por_categoria[0] if por_categoria else None
        contexto.update({
            "por_categoria": barras([(nombres[f["categoria"]], f["total"]) for f in por_categoria]),
            "mayor": {"nombre": nombres[mayor["categoria"]], "total": mayor["total"], "porcentaje": round(mayor["total"] * 100 / total)} if mayor else None,
            "promedio": total // contexto["registros_mes"] if contexto["registros_mes"] else 0,
        })
        return contexto


class NominaView(MovimientosView):
    vista = "nomina"
    modelo = PagoNomina
    form_class = PagoNominaForm
    plantilla = "finanzas/nomina.html"
    plantilla_form = "finanzas/pago_form.html"
    campos_busqueda = tuple(f"empleado__{campo}" for campo in Empleado.CAMPOS_NOMBRE) + ("empleado__apodo", "nota")
    url_lista, url_editar, url_eliminar = "nomina", "pago_editar", "pago_eliminar"
    singular = "pago"
    etiqueta_buscar = "Buscar empleado…"

    def get_queryset(self):
        return super().get_queryset().select_related("empleado")

    def sugerencias(self):
        campos = [campo for campo in self.campos_busqueda if campo.startswith("empleado__")]
        empleados = Empleado.objects.filter(pk__in=self.coincidencias(*campos).values("empleado"))
        return [
            {"texto": e.nombre_completo, "detalle": "", "iniciales": e.iniciales, "apodo": e.apodo}
            for e in empleados.order_by("primer_nombre", "primer_apellido", "pk")
        ]

    def describir(self, registro):
        return f"{registro.empleado} · {registro.get_concepto_display()} · {formato_cop(registro.pagado)}"

    def total(self, qs):
        # Lo que cuenta como nómina: el anticipo cuenta cuando se da, no otra vez al descontarlo.
        return qs.aggregate(s=Sum(F("valor") - F("descuento_anticipos")))["s"] or 0

    def post(self, request, pk=None):
        # El descuento de anticipos se calcula en el servidor (finanzas/servicios.py).
        objeto = self.get_objeto()
        self.exigir(objeto)
        # Antes de enlazar el formulario: ModelForm cambia la instancia al validar.
        anterior = servicios.datos_clave(objeto) if objeto else None
        form = self.form_class(request.POST, **self.get_form_kwargs(objeto))
        if form.is_valid():
            try:
                datos = form.cleaned_data
                abono = (datos["prestamo"], datos["abono_capital"], datos["abono_interes"])
                pago = servicios.guardar_pago(form.save(commit=False), request.user, anterior, abono)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                texto = f"Pago {pago.codigo} {'registrado' if objeto is None else 'guardado'}: {pago.empleado} · {pago.get_concepto_display()}."
                if pago.descuento_anticipos:
                    texto += f" Se descontó un anticipo de {formato_cop(pago.descuento_anticipos)}."
                if pago.descuento_prestamo:
                    texto += f" Abonó {formato_cop(pago.descuento_prestamo)} a su préstamo: recibe {formato_cop(pago.entregado)}."
                messages.success(request, texto)
                return self.despues_de_guardar(pago, objeto is None)
        return self.mostrar_form(objeto, form)

    def contexto_extra(self):
        contexto = super().contexto_extra()
        del_mes = self.del_mes()
        por_empleado = list(
            del_mes.values("empleado").annotate(total=Sum(F("valor") - F("descuento_anticipos"))).order_by("-total")
        )
        nombres = {e.pk: e.nombre_con_apodo for e in Empleado.objects.filter(pk__in=[f["empleado"] for f in por_empleado])}
        contexto.update({
            "por_empleado": barras([(nombres[f["empleado"]], f["total"]) for f in por_empleado]),
            "produccion": Empleado.objects.filter(activo=True, tipo=Empleado.Tipo.PRODUCCION).count(),
            "anticipos_mes": del_mes.filter(concepto=PagoNomina.Concepto.ANTICIPO).aggregate(s=Sum("valor"))["s"] or 0,
            "anticipos_pendientes": self.anticipos_pendientes(),
        })
        return contexto

    def contexto_form(self, form):
        return {
            "saldos_anticipo": {p["empleado"].pk: p["saldo"] for p in self.anticipos_pendientes()},
            "empleado_sel": elegido(form, "empleado"),
            "prestamos_empleados": self.prestamos_de_empleados(form.instance),
        }

    def prestamos_de_empleados(self, pago):
        """{empleado: [préstamos con saldo]} para el popup; el del propio pago suma lo que ya abonó."""
        actual = servicios.abono_de(pago)
        movimientos = list(caja.abiertos().filter(tipo=MovimientoCaja.Tipo.PRESTAMO_OTORGADO, empleado__isnull=False))
        if actual and actual.movimiento_id not in {m.pk for m in movimientos}:
            movimientos.append(actual.movimiento)
        por_empleado = {}
        for m in movimientos:
            propio = actual.capital if actual and actual.movimiento_id == m.pk else 0
            cuota_capital, cuota_interes = caja.cuota_sugerida(m)
            por_empleado.setdefault(m.empleado_id, []).append({
                "id": m.pk, "texto": f"{m.codigo} del {m.fecha:%d/%m/%Y}", "saldo": caja.capital_pendiente(m) + propio,
                "cuota": cuota_capital + cuota_interes, "capital": cuota_capital, "interes": cuota_interes,
            })
        return por_empleado

    def anticipos_pendientes(self):
        con_anticipos = PagoNomina.objects.filter(activo=True, concepto=PagoNomina.Concepto.ANTICIPO).values("empleado")
        saldos = ((e, servicios.saldo_anticipos(e)) for e in Empleado.objects.filter(pk__in=con_anticipos).order_by("primer_nombre"))
        return [{"empleado": empleado, "saldo": saldo} for empleado, saldo in saldos if saldo > 0]


def elegido(form, campo):
    """El registro elegido en un combobox: lo que se envió (si es válido) o lo guardado."""
    if form.is_bound:
        return form.cleaned_data.get(campo) if hasattr(form, "cleaned_data") else None
    return getattr(form.instance, campo, None) if getattr(form.instance, f"{campo}_id", None) else None


class ProveedoresView(CatalogoView):
    vista = "proveedores"
    modelo = Proveedor
    form_class = ProveedorForm
    plantilla = "finanzas/proveedores.html"
    plantilla_form = "finanzas/proveedor_form.html"
    campos_busqueda = ("nombre", "nota")
    url_lista, url_editar, url_eliminar = "proveedores", "proveedor_editar", "proveedor_eliminar"
    url_busqueda = "buscar_proveedores"
    singular = "proveedor"

    def get_queryset(self):
        activas = Q(compras__activo=True)
        return super().get_queryset().select_related("creado_por").annotate(
            total_compras=Sum("compras__valor", filter=activas), n_compras=Count("compras", filter=activas)
        )

    def contexto_extra(self):
        return {"total": Proveedor.objects.filter(activo=True).count()}


def _pagar_factura(request, modelo, vista, pk):
    """Popup «Registrar pago» de una compra o gasto por pagar (pago total, con fecha y medio)."""
    factura = get_object_or_404(modelo, pk=pk, activo=True)
    volver = volver_seguro(request, request.POST.get("volver") or request.GET.get("volver"), f"{reverse(vista)}?mes={factura.fecha:%Y-%m}")
    form = PagoFacturaForm(request.POST or None, factura=factura)
    if request.method == "POST" and form.is_valid():
        try:
            servicios.registrar_pago(factura, form.cleaned_data["fecha_pago"], form.cleaned_data["medio_pago"], request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, f"Pago registrado: {factura} · {formato_cop(factura.valor)}.")
            return redirigir(request, volver)
    return render_popup(request, "finanzas/pagar_factura.html", {"form": form, "factura": factura, "volver": volver, "tipo": modelo._meta.verbose_name})


@requiere_permiso("compras", "editar")
def pagar_compra(request, pk):
    return _pagar_factura(request, Compra, "compras", pk)


@requiere_permiso("gastos", "editar")
def pagar_gasto(request, pk):
    return _pagar_factura(request, Gasto, "gastos", pk)


eliminar_compra = vista_eliminar(Compra, "compras", "compras", por_mes=True)
eliminar_gasto = vista_eliminar(Gasto, "gastos", "gastos", por_mes=True)
eliminar_proveedor = vista_eliminar(Proveedor, "proveedores", "proveedores")


@require_POST
@requiere_permiso("nomina", "eliminar")
def eliminar_pago(request, pk):
    pago = get_object_or_404(PagoNomina.objects.select_related("empleado"), pk=pk, activo=True)
    try:
        servicios.eliminar_pago(pago, request.user)
        messages.success(request, f"Pago eliminado: {pago}.")
    except ValidationError as error:
        for mensaje in error.messages:
            messages.error(request, mensaje)
    return redirect(f"{reverse('nomina')}?mes={pago.fecha:%Y-%m}")


def _resultado_proveedor(proveedor):
    return {"id": proveedor.pk, "texto": proveedor.nombre, "detalle": " · ".join(filter(None, [proveedor.nota, proveedor.telefono])), "iniciales": proveedor.iniciales}


@requiere_permiso("proveedores", "buscar")
def buscar_proveedores(request):
    proveedores = filtrar_por_texto(Proveedor.objects.filter(activo=True), request.GET.get("q", ""), ("nombre", "nota"))
    return JsonResponse({"resultados": [_resultado_proveedor(p) for p in proveedores[:10]]})


@require_POST
@requiere_permiso("proveedores", "crear")
def proveedor_rapido(request):
    form = ProveedorRapidoForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errores": form.errors}, status=400)
    form.instance.registrar_autor(request.user)
    return JsonResponse(_resultado_proveedor(form.save()), status=201)
