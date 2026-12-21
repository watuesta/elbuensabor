"""Finanzas (propuesta aprobada): Compras, Nómina, Gastos y Proveedores. Solo Admin y Super admin."""

from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, F, Q, Sum
from django.http import JsonResponse
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.busqueda import filtrar_por_texto
from core.catalogo import CatalogoView, vista_eliminar
from core.formato import formato_cop
from core.permisos import puede, requiere_permiso
from operacion.views import es_htmx, render_popup, volver_seguro
from operacion.views_calendario import leer_mes, mover_mes
from personas.models import Empleado

from . import servicios, totales
from .forms import CompraForm, GastoForm, PagoFacturaForm, PagoNominaForm, ProveedorForm, ProveedorRapidoForm
from .models import Compra, Factura, Gasto, PagoNomina, Proveedor


DIAS_AVISO = timedelta(days=totales.DIAS_AVISO)  # «vence pronto»


def barras(filas):
    """[(etiqueta, valor)] -> filas con el ancho de la barra relativo al mayor."""
    filas = [(etiqueta, valor) for etiqueta, valor in filas if valor]
    maximo = max((v for _, v in filas), default=0)
    return [{"etiqueta": e, "valor": v, "ancho": round(v * 100 / maximo, 1) if maximo else 0} for e, v in filas]


class MovimientosView(CatalogoView):
    """Lista del mes elegido (?mes=AAAA-MM) con formulario lateral."""

    titulo_mes = ""  # "Compras de", "Gastos de"…
    lateral_siempre = True

    def mes(self):
        # Al editar sin ?mes, el mes del registro (así la fila sale en la lista y resaltada).
        if not self.request.GET.get("mes") and self.kwargs.get("pk"):
            objeto = self.modelo.objects.filter(pk=self.kwargs["pk"]).only("fecha").first()
            if objeto:
                return objeto.fecha.replace(day=1)
        return leer_mes(self.request.GET.get("mes"))

    def del_mes(self):
        primero = self.mes()
        return self.modelo.objects.filter(activo=True, fecha__year=primero.year, fecha__month=primero.month)

    def solo_por_pagar(self):
        """?estado=por_pagar: las facturas sin pagar de todos los meses, la que vence primero arriba."""
        return issubclass(self.modelo, Factura) and self.request.GET.get("estado") == "por_pagar"

    def get_queryset(self):
        qs = super().get_queryset()
        if self.solo_por_pagar():
            return qs.filter(pagada=False).order_by(F("fecha_limite").asc(nulls_last=True), "fecha", "pk")
        primero = self.mes()
        return qs.filter(fecha__year=primero.year, fecha__month=primero.month)

    def despues_de_guardar(self, objeto, creado):
        return redirect(f"{reverse(self.url_lista)}?mes={objeto.fecha:%Y-%m}")

    def contexto_extra(self):
        primero = self.mes()
        del_mes = self.del_mes()
        return {
            "mes": primero,
            "mes_anterior": mover_mes(primero, -1),
            "mes_siguiente": mover_mes(primero, 1),
            "total_mes": self.total(del_mes),
            "total_lista": self.total(self.get_queryset()),  # con la búsqueda aplicada
            "registros_mes": del_mes.count(),
            "lateral_siempre": True,
            "consulta_lista": "?estado=por_pagar" if self.solo_por_pagar() else f"?mes={primero:%Y-%m}",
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
    campos_busqueda = ("proveedor__nombre", "detalle", "nota")
    url_lista, url_editar, url_eliminar = "compras", "compra_editar", "compra_eliminar"
    singular = "compra"
    texto_nuevo = "Nueva compra"
    etiqueta_buscar = "Buscar proveedor o insumo…"

    def get_queryset(self):
        return super().get_queryset().select_related("proveedor")

    def mostrar(self, objeto, form):
        self.form_actual = form
        return super().mostrar(objeto, form)

    def contexto_extra(self):
        contexto = super().contexto_extra()
        por_proveedor = list(self.del_mes().values("proveedor").annotate(total=Sum("valor")).order_by("-total"))
        nombres = dict(Proveedor.objects.filter(pk__in=[f["proveedor"] for f in por_proveedor]).values_list("pk", "nombre"))
        principal = por_proveedor[0] if por_proveedor else None
        contexto.update({
            "por_proveedor": barras([(nombres[f["proveedor"]], f["total"]) for f in por_proveedor]),
            "principal": {"nombre": nombres[principal["proveedor"]], "total": principal["total"]} if principal else None,
            "promedio": contexto["total_mes"] // contexto["registros_mes"] if contexto["registros_mes"] else 0,
            "proveedor_sel": elegido(getattr(self, "form_actual", None), "proveedor"),
        })
        return contexto


class GastosView(MovimientosView):
    vista = "gastos"
    modelo = Gasto
    form_class = GastoForm
    plantilla = "finanzas/gastos.html"
    campos_busqueda = ("detalle", "nota")
    url_lista, url_editar, url_eliminar = "gastos", "gasto_editar", "gasto_eliminar"
    singular = "gasto"
    etiqueta_buscar = "Buscar gasto…"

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
    campos_busqueda = tuple(f"empleado__{campo}" for campo in Empleado.CAMPOS_NOMBRE) + ("empleado__apodo", "nota")
    url_lista, url_editar, url_eliminar = "nomina", "pago_editar", "pago_eliminar"
    singular = "pago"
    etiqueta_buscar = "Buscar empleado…"

    def get_queryset(self):
        return super().get_queryset().select_related("empleado")

    def total(self, qs):
        # Lo que salió de caja: el anticipo cuenta cuando se da, no otra vez al descontarlo.
        return qs.aggregate(s=Sum(F("valor") - F("descuento_anticipos")))["s"] or 0

    def mostrar(self, objeto, form):
        self.form_actual = form
        return super().mostrar(objeto, form)

    def post(self, request, pk=None):
        # El descuento de anticipos se calcula en el servidor (finanzas/servicios.py).
        objeto = self.get_objeto()
        if not puede(request.user, self.vista, self.accion(objeto)):
            raise PermissionDenied
        # Antes de enlazar el formulario: ModelForm cambia la instancia al validar.
        anterior = servicios.datos_clave(objeto) if objeto else None
        form = self.form_class(request.POST, **self.get_form_kwargs(objeto))
        if form.is_valid():
            try:
                pago = servicios.guardar_pago(form.save(commit=False), request.user, anterior)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                texto = f"Pago {'registrado' if objeto is None else 'guardado'}: {pago.empleado} · {pago.get_concepto_display()}."
                if pago.descuento_anticipos:
                    texto += f" Se descontó un anticipo de {formato_cop(pago.descuento_anticipos)}."
                messages.success(request, texto)
                return self.despues_de_guardar(pago, objeto is None)
        return self.mostrar(objeto, form)

    def contexto_extra(self):
        contexto = super().contexto_extra()
        del_mes = self.del_mes()
        por_empleado = list(
            del_mes.values("empleado").annotate(total=Sum(F("valor") - F("descuento_anticipos"))).order_by("-total")
        )
        nombres = {e.pk: e.nombre_con_apodo for e in Empleado.objects.filter(pk__in=[f["empleado"] for f in por_empleado])}
        con_anticipos = PagoNomina.objects.filter(activo=True, concepto=PagoNomina.Concepto.ANTICIPO).values("empleado")
        pendientes = []
        for empleado in Empleado.objects.filter(pk__in=con_anticipos).order_by("primer_nombre"):
            saldo = servicios.saldo_anticipos(empleado)
            if saldo > 0:
                pendientes.append({"empleado": empleado, "saldo": saldo})
        contexto.update({
            "por_empleado": barras([(nombres[f["empleado"]], f["total"]) for f in por_empleado]),
            "produccion": Empleado.objects.filter(activo=True, tipo=Empleado.Tipo.PRODUCCION).count(),
            "anticipos_mes": del_mes.filter(concepto=PagoNomina.Concepto.ANTICIPO).aggregate(s=Sum("valor"))["s"] or 0,
            "anticipos_pendientes": pendientes,
            "saldos_anticipo": {p["empleado"].pk: p["saldo"] for p in pendientes},
            "empleado_sel": elegido(getattr(self, "form_actual", None), "empleado"),
        })
        return contexto


def elegido(form, campo):
    """El registro elegido en un combobox: lo que se envió (si es válido) o lo guardado."""
    if form is None:
        return None
    if form.is_bound:
        return form.cleaned_data.get(campo) if hasattr(form, "cleaned_data") else None
    return getattr(form.instance, campo, None) if getattr(form.instance, f"{campo}_id", None) else None


class ProveedoresView(CatalogoView):
    vista = "proveedores"
    modelo = Proveedor
    form_class = ProveedorForm
    plantilla = "finanzas/proveedores.html"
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
            if es_htmx(request):
                respuesta = HttpResponse()
                respuesta["HX-Redirect"] = volver
                return respuesta
            return redirect(volver)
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
