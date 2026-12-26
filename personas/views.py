from django.contrib import messages
from django.db.models import Avg
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from core.busqueda import filtrar_por_texto
from core.catalogo import CatalogoView, vista_eliminar
from core.formato import formato_cop, formato_porcentaje
from core.permisos import puede, requiere_permiso

from .forms import ClienteForm, ClienteRapidoForm, EmpleadoForm
from .models import Cliente, Empleado

CAMPOS_EMPLEADO = Empleado.CAMPOS_NOMBRE + ("apodo",)
CAMPOS_CLIENTE = Cliente.CAMPOS_NOMBRE + ("nombre_negocio",)


class EmpleadosView(CatalogoView):
    vista = "empleados"
    modelo = Empleado
    form_class = EmpleadoForm
    plantilla = "personas/empleados.html"
    plantilla_form = "personas/empleado_form.html"
    campos_busqueda = CAMPOS_EMPLEADO
    url_lista = "empleados"
    url_editar = "empleado_editar"
    url_eliminar = "empleado_eliminar"
    url_busqueda = "buscar_empleados"
    singular = "empleado"

    def get_queryset(self):
        return super().get_queryset().select_related("creado_por")

    def get_form_kwargs(self, objeto):
        puede_cambiar = puede(self.request.user, "empleados", "cambiar_porcentaje")
        return {**super().get_form_kwargs(objeto), "puede_cambiar_porcentaje": puede_cambiar}

    def despues_de_guardar(self, objeto, creado):
        if not creado and not objeto.es_repartidor:
            from operacion.entregas import saldo_comision  # evita la importación circular personas ↔ operacion

            saldo = saldo_comision(objeto)
            if saldo < 0:
                # Ya no gana comisión: no se le descuenta solo.
                messages.warning(self.request, f"A {objeto} se le habían pagado {formato_cop(-saldo)} de más como repartidor: descuéntalos en Nómina.")
        return super().despues_de_guardar(objeto, creado)

    def contexto_extra(self):
        activos = Empleado.objects.filter(activo=True)
        repartidores = activos.filter(tipo=Empleado.Tipo.REPARTIDOR)
        return {
            "total": activos.count(),
            "repartidores": repartidores.count(),
            "promedio": repartidores.aggregate(p=Avg("porcentaje_ganancia"))["p"],
        }


class ClientesView(CatalogoView):
    vista = "clientes"
    modelo = Cliente
    form_class = ClienteForm
    plantilla = "personas/clientes.html"
    plantilla_form = "personas/cliente_form.html"
    campos_busqueda = CAMPOS_CLIENTE
    url_lista = "clientes"
    url_editar = "cliente_editar"
    url_eliminar = "cliente_eliminar"
    url_busqueda = "buscar_clientes"
    singular = "cliente"
    etiqueta_buscar = "Buscar cliente o negocio…"

    def contexto_extra(self):
        activos = Cliente.objects.filter(activo=True)
        return {"total": activos.count(), "con_negocio": activos.exclude(nombre_negocio="").count()}


eliminar_empleado = vista_eliminar(Empleado, "empleados", "empleados")
eliminar_cliente = vista_eliminar(Cliente, "clientes", "clientes")


def _resultado_cliente(cliente):
    detalle = " · ".join(filter(None, [cliente.nombre_negocio, cliente.telefono]))
    return {"id": cliente.pk, "texto": cliente.nombre_completo, "detalle": detalle, "iniciales": cliente.iniciales}


@requiere_permiso("empleados", "buscar")
def buscar_empleados(request):
    ver_porcentaje = puede(request.user, "empleados", "ver")
    # ?detalle=0 deja la lista sin la línea de detalle (Despachos ya muestra la comisión al lado).
    con_detalle = request.GET.get("detalle") != "0"
    empleados = Empleado.objects.filter(activo=True)
    # Despachos, pedidos y entregas solo buscan repartidores (?tipo=REPARTIDOR).
    if request.GET.get("tipo") in Empleado.Tipo.values:
        empleados = empleados.filter(tipo=request.GET["tipo"])
    empleados = filtrar_por_texto(empleados, request.GET.get("q", ""), CAMPOS_EMPLEADO)
    resultados = [
        {
            "id": e.pk,
            "texto": e.nombre_completo,
            "apodo": e.apodo,
            "detalle": (formato_porcentaje(e.porcentaje_ganancia) if e.es_repartidor else e.get_tipo_display())
            if ver_porcentaje and con_detalle
            else "",
            "iniciales": e.iniciales,
            # Para la vista previa de la ganancia (Ventas); solo a quien ya ve el porcentaje.
            "porcentaje": float(e.porcentaje_ganancia) if ver_porcentaje and e.es_repartidor else None,
        }
        for e in empleados[:10]
    ]
    return JsonResponse({"resultados": resultados})


@requiere_permiso("clientes", "buscar")
def buscar_clientes(request):
    clientes = filtrar_por_texto(Cliente.objects.filter(activo=True), request.GET.get("q", ""), CAMPOS_CLIENTE)
    return JsonResponse({"resultados": [_resultado_cliente(c) for c in clientes[:10]]})


@require_POST
@requiere_permiso("clientes", "crear_rapido")
def cliente_rapido(request):
    form = ClienteRapidoForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errores": form.errors}, status=400)
    form.instance.registrar_autor(request.user)
    cliente = form.save()
    return JsonResponse(_resultado_cliente(cliente), status=201)


