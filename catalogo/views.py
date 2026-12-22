import json

from django.http import JsonResponse

from core.busqueda import filtrar_por_texto
from core.catalogo import CatalogoView, vista_eliminar
from core.formato import formato_cop
from core.permisos import puede, requiere_permiso

from .forms import ProductoForm
from .models import Producto


class ProductosView(CatalogoView):
    vista = "productos"
    modelo = Producto
    form_class = ProductoForm
    plantilla = "catalogo/productos.html"
    plantilla_form = "catalogo/producto_form.html"
    campos_busqueda = ("nombre",)
    url_lista = "productos"
    url_editar = "producto_editar"
    url_eliminar = "producto_eliminar"
    url_busqueda = "buscar_productos"
    singular = "producto"

    def contexto_extra(self):
        return {
            "total": Producto.objects.filter(activo=True).count(),
            "tipos": " · ".join(Producto.Tipo.labels),
        }

    def contexto_form(self, form):
        return {"unidad_por_tipo_json": json.dumps({t.value: u.value for t, u in Producto.UNIDAD_POR_TIPO.items()})}


eliminar_producto = vista_eliminar(Producto, "productos", "productos")


@requiere_permiso("productos", "buscar")
def buscar_productos(request):
    ver_costo = puede(request.user, "productos", "ver")
    productos = filtrar_por_texto(Producto.objects.filter(activo=True), request.GET.get("q", ""), ["nombre"])
    resultados = []
    for p in productos[:10]:
        detalle = [p.get_tipo_display(), p.unidad]
        if ver_costo:
            detalle.append(formato_cop(p.costo_unitario))
        resultados.append(
            {
                "id": p.pk,
                "texto": p.nombre,
                "detalle": " · ".join(detalle),
                "unidad": p.unidad,
                # Info no ve valores en dinero.
                "costo": p.costo_unitario if ver_costo else None,
            }
        )
    return JsonResponse({"resultados": resultados})
