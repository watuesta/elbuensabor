"""Movimientos de caja: aportes, retiros, inversiones, ahorros y préstamos. Solo Admin y Super admin.

Las reglas están en finanzas/caja.py; aquí, la lista con filtros, el detalle y los popups.
"""

from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.busqueda import filtrar_por_texto
from core.catalogo import CatalogoView
from core.codigos import buscar_codigo
from core.formato import formato_cop
from core.permisos import puede, requiere_permiso
from core.popups import redirigir, render_popup
from operacion.views_calendario import leer_mes, mover_mes
from personas.models import Empleado

from . import caja
from .forms import AbonoForm, CierreForm, MovimientoCajaForm
from .models import AbonoCaja, MovimientoCaja
from .views import elegido

Tipo = MovimientoCaja.Tipo
CAMPOS_BUSQUEDA = (
    "persona", "nota", "empleado__apodo", *(f"empleado__{campo}" for campo in Empleado.CAMPOS_NOMBRE)
)


def _fecha(texto):
    try:
        return date.fromisoformat(texto or "")
    except ValueError:
        return None


def con_situacion(movimiento):
    """Lo que la lista muestra además de los campos: pendiente por volver o por pagar, o el total ahorrado."""
    movimiento.pendiente = caja.capital_pendiente(movimiento)
    if movimiento.es_ahorro:
        movimiento.saldo = caja.saldo_ahorro(movimiento)
    return movimiento


class MovimientosCajaView(CatalogoView):
    vista = "movimientos_caja"
    modelo = MovimientoCaja
    form_class = MovimientoCajaForm
    plantilla = "finanzas/movimientos_caja.html"
    plantilla_form = "finanzas/movimiento_caja_form.html"
    campos_busqueda = CAMPOS_BUSQUEDA
    url_lista, url_editar, url_eliminar = "movimientos_caja", "movimiento_caja_editar", "movimiento_caja_eliminar"
    singular = "movimiento"
    etiqueta_buscar = "Buscar persona o destino…"

    def filtros(self):
        datos = self.request.GET
        desde, hasta = _fecha(datos.get("desde")), _fecha(datos.get("hasta"))
        return {
            "tipo": datos.get("tipo") if datos.get("tipo") in Tipo.values else "",
            "estado": datos.get("estado") if datos.get("estado") in MovimientoCaja.Estado.values else "",
            "desde": desde,
            "hasta": hasta,
            "mes": leer_mes(datos.get("mes")),
        }

    def todas_las_fechas(self, f):
        """Lo abierto y los ahorros se ven completos, sin importar el mes."""
        completo = f["estado"] == MovimientoCaja.Estado.ABIERTO or f["tipo"] == Tipo.AHORRO
        return completo and not (f["desde"] or f["hasta"])

    def en_pantalla(self):
        """Los movimientos que abarcan los filtros (sin la búsqueda)."""
        f = self.filtros()
        qs = MovimientoCaja.objects.filter(activo=True)
        if f["tipo"]:
            qs = qs.filter(tipo=f["tipo"])
        if f["estado"]:
            qs = qs.filter(estado=f["estado"])
        if f["desde"] or f["hasta"]:
            if f["desde"]:
                qs = qs.filter(fecha__gte=f["desde"])
            if f["hasta"]:
                qs = qs.filter(fecha__lte=f["hasta"])
        elif not self.todas_las_fechas(f):
            qs = qs.filter(fecha__year=f["mes"].year, fecha__month=f["mes"].month)
        return qs

    def get_queryset(self):
        texto = self.texto_busqueda()
        pk, _ = buscar_codigo(MovimientoCaja, texto)
        if pk and MovimientoCaja.objects.filter(pk=pk, activo=True).exists():
            qs = MovimientoCaja.objects.filter(pk=pk)  # buscado por su código: sale aunque sea de otro mes
        else:
            qs = filtrar_por_texto(self.en_pantalla(), texto, self.campos_busqueda)
        return qs.select_related("empleado").prefetch_related("abonos").order_by("-fecha", "-pk")

    def get(self, request, pk=None):
        if pk is None and "sugerencias" in request.GET:
            return JsonResponse({"resultados": self.sugerencias()})
        return super().get(request, pk)

    def sugerencias(self):
        nombres = [m.con_quien for m in self.get_queryset() if m.con_quien]
        return [{"id": n, "texto": nombre, "detalle": ""} for n, nombre in enumerate(list(dict.fromkeys(nombres))[:10])]

    def contexto_extra(self):
        f = self.filtros()
        con_periodo = bool(f["desde"] or f["hasta"])
        # Los filtros que se conservan al cambiar de mes y al buscar.
        filtros = "".join(f"&{clave}={f[clave]}" for clave in ("tipo", "estado") if f[clave])
        periodo = (
            "".join(f"&{clave}={f[clave].isoformat()}" for clave in ("desde", "hasta") if f[clave])
            if con_periodo else f"&mes={f['mes']:%Y-%m}"
        )
        consulta = "?" + (periodo + filtros)[1:]
        objetos = [con_situacion(m) for m in self.get_queryset()]
        for m in objetos:  # las mismas condiciones del detalle: no ofrecer lo que se va a rechazar
            m.se_puede_editar = puede(self.request.user, self.vista, "editar") and not (m.cerrado and m.motivo_cierre)
            m.se_puede_eliminar = (
                puede(self.request.user, self.vista, "eliminar") and not m.cerrado
                and not any(a.activo for a in m.abonos.all())
            )
        return {
            "objetos": objetos,
            "saldos": caja.saldos_caja(),
            "tipos": Tipo.choices,
            "estados": MovimientoCaja.Estado.choices,
            "filtros": f,
            "con_periodo": con_periodo,
            "todas_las_fechas": self.todas_las_fechas(f),
            "mes": f["mes"],
            "mes_anterior": mover_mes(f["mes"], -1),
            "mes_siguiente": mover_mes(f["mes"], 1),
            "filtros_url": filtros,
            "consulta_lista": consulta,
            "url_busqueda": f"{reverse(self.url_lista)}{consulta}&sugerencias=1",
        }

    def post(self, request, pk=None):
        objeto = self.get_objeto()
        self.exigir(objeto)
        form = self.form_class(request.POST, **self.get_form_kwargs(objeto))
        if form.is_valid():
            movimiento = form.save(commit=False)
            try:
                caja.guardar_movimiento(movimiento, request.user)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                verbo = "registrado" if objeto is None else "guardado"
                messages.success(request, f"Movimiento {movimiento.codigo} {verbo}: {movimiento}.")
                return redirigir(request, reverse("movimiento_caja", args=[movimiento.pk]))
        # La validación cambió la instancia: el popup se arma con lo guardado.
        return self.mostrar_form(self.get_objeto(), form)

    def url_volver(self, objeto):
        return reverse("movimiento_caja", args=[objeto.pk]) if objeto else reverse(self.url_lista)

    def contexto_form(self, form):
        nombres = (
            MovimientoCaja.objects.filter(activo=True).exclude(persona="")
            .values_list("persona", flat=True).order_by("persona").distinct()
        )
        return {"empleado_sel": elegido(form, "empleado"), "personas": nombres}


def _movimiento(pk):
    return get_object_or_404(MovimientoCaja.objects.select_related("empleado", "creado_por"), pk=pk, activo=True)


def _detalle(movimiento):
    return reverse("movimiento_caja", args=[movimiento.pk])


@requiere_permiso("movimientos_caja")
def movimiento_caja(request, pk):
    movimiento = _movimiento(pk)
    abonos = list(
        movimiento.abonos.filter(activo=True).select_related("creado_por", "pago_nomina").order_by("fecha", "pk")
    )
    cuotas = caja.cuotas_de(movimiento)
    manual = movimiento.cerrado and bool(movimiento.motivo_cierre)
    for abono in abonos:
        abono.se_puede_cambiar = not abono.pago_nomina_id and not (manual and not abono.tras_cierre)
    usuario = request.user
    ahorro = {}
    if movimiento.es_ahorro:
        historia = caja.historia_ahorro(movimiento, abonos)
        for abono, total in historia:
            abono.total_despues = total
        abonos = [abono for abono, _ in reversed(historia)]  # lo último, arriba
        ahorro = {
            "total_ahorro": historia[-1][1] if historia else movimiento.valor,
            "total_agregado": movimiento.valor + sum(a.agregado for a in abonos),
            "total_sacado": sum(a.capital for a in abonos),
            "puede_eliminar_abono": puede(usuario, "movimientos_caja", "eliminar"),
        }
    return render(request, "finanzas/movimiento_caja.html", {
        **ahorro,
        "m": movimiento,
        "abonos": abonos,
        "cuotas": cuotas,
        "pendiente": caja.capital_pendiente(movimiento),
        "devuelto": sum(a.capital for a in abonos),
        "extra": sum(a.extra for a in abonos),
        "recuperado": sum(a.recuperado for a in abonos),
        "total_interes": sum(c.interes for c in cuotas),
        "puede_abonar": caja.admite_abonos(movimiento) and puede(usuario, "movimientos_caja", "crear"),
        "puede_editar": puede(usuario, "movimientos_caja", "editar") and not manual,
        "puede_cerrar": movimiento.tiene_estado and not movimiento.cerrado and puede(usuario, "movimientos_caja", "cerrar"),
        "puede_deshacer": manual and not any(a.tras_cierre for a in abonos) and puede(usuario, "movimientos_caja", "cerrar"),
        "puede_eliminar": not abonos and not movimiento.cerrado and puede(usuario, "movimientos_caja", "eliminar"),
    })


@requiere_permiso("movimientos_caja", "crear")
def abono(request, pk, abono_pk=None):
    movimiento = _movimiento(pk)
    if not (movimiento.tiene_estado or movimiento.es_ahorro):
        return redirect(_detalle(movimiento))
    actual = get_object_or_404(AbonoCaja, pk=abono_pk, movimiento=movimiento, activo=True) if abono_pk else None
    sacar = movimiento.es_ahorro and (
        actual.capital > 0 if actual else (request.POST or request.GET).get("sacar") == "1"
    )
    form = AbonoForm(request.POST or None, movimiento=movimiento, abono=actual)
    if request.method == "POST" and form.is_valid():
        datos = form.cleaned_data
        try:
            guardado = caja.guardar_abono(
                movimiento, request.user, datos["fecha"], abono=actual, monto=datos.get("monto") or 0,
                capital=datos.get("capital") or 0, interes=datos.get("interes") or 0,
                medio=datos["medio_pago"], nota=datos["nota"], sacar=sacar,
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            valor = formato_cop(guardado.total)
            if movimiento.es_ahorro:
                que = "Sacado del ahorro" if sacar else "Agregado al ahorro"
                total = formato_cop(caja.saldo_ahorro(_movimiento(pk)))
                messages.success(request, f"{que}: {valor}. Ahora hay {total}.")
            else:
                que = "Devolución" if movimiento.es_colocacion else "Abono"
                messages.success(request, f"{que} registrado: {valor}.")
            return redirigir(request, _detalle(movimiento))
    return render_popup(request, "finanzas/abono_form.html", {
        "form": form, "m": movimiento, "abono": actual, "volver": _detalle(movimiento), "sacar": sacar,
        "pendiente": caja.capital_pendiente(movimiento), "por_recuperar": caja.por_recuperar(movimiento),
        "total_ahorro": caja.saldo_ahorro(movimiento) if movimiento.es_ahorro else 0,
    })


@requiere_permiso("movimientos_caja", "cerrar")
def cerrar(request, pk):
    movimiento = _movimiento(pk)
    form = CierreForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            cerrado = caja.cerrar(movimiento, form.cleaned_data["fecha"], form.cleaned_data["motivo"], request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            perdida = f" Pérdida: {formato_cop(cerrado.perdida)}." if cerrado.perdida else ""
            messages.success(request, f"Movimiento cerrado.{perdida}")
            return redirigir(request, _detalle(movimiento))
    return render_popup(request, "finanzas/cerrar_movimiento.html", {
        "form": form, "m": movimiento, "volver": _detalle(movimiento), "pendiente": caja.capital_pendiente(movimiento),
    })


def _accion(request, funcion, exito, destino, *args):
    try:
        funcion(*args)
        messages.success(request, exito)
    except ValidationError as error:
        for mensaje in error.messages:
            messages.error(request, mensaje)
    return redirect(destino)


@require_POST
@requiere_permiso("movimientos_caja", "cerrar")
def deshacer_cierre(request, pk):
    movimiento = _movimiento(pk)
    return _accion(request, caja.deshacer_cierre, "Cierre deshecho.", _detalle(movimiento), movimiento, request.user)


@require_POST
@requiere_permiso("movimientos_caja", "eliminar")
def eliminar_abono(request, pk, abono_pk):
    movimiento = _movimiento(pk)
    registro = get_object_or_404(AbonoCaja, pk=abono_pk, movimiento=movimiento, activo=True)
    exito = "Registro eliminado." if movimiento.es_ahorro else "Abono eliminado."
    return _accion(request, caja.eliminar_abono, exito, _detalle(movimiento), registro, request.user)


@require_POST
@requiere_permiso("movimientos_caja", "eliminar")
def eliminar_movimiento(request, pk):
    movimiento = _movimiento(pk)
    try:
        caja.eliminar_movimiento(movimiento, request.user)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect(_detalle(movimiento))
    messages.success(request, f"Movimiento eliminado: {movimiento}.")
    return redirect(f"{reverse('movimientos_caja')}?mes={movimiento.fecha:%Y-%m}")
