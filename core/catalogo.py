"""Vista base de las pantallas de catálogo: lista con buscador + formulario lateral.

Productos, Empleados, Clientes y Usuarios comparten la misma forma (mockups 07–10):
- GET  /<lista>/                 lista + formulario "Nuevo …" (si el rol puede crear)
- POST /<lista>/                 crea
- GET  /<lista>/<pk>/editar/     lista + formulario con el registro (si el rol puede editar)
- POST /<lista>/<pk>/editar/     guarda
- POST /<lista>/<pk>/eliminar/   borrado lógico (activo = False)
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.decorators.http import require_POST

from .busqueda import filtrar_por_texto
from .models import Auditable
from .permisos import PERMISOS, puede, requiere_permiso


class CatalogoView(View):
    vista = None  # clave en core.permisos.PERMISOS
    modelo = None
    form_class = None
    plantilla = None
    campos_busqueda = ()
    url_lista = None  # nombres de URL: lista, editar, eliminar y endpoint del buscador
    url_editar = None
    url_eliminar = None
    url_busqueda = None
    singular = None  # "producto" -> "Nuevo producto", "Editar producto"
    texto_nuevo = None  # por defecto "Nuevo <singular>"; p. ej. "Nueva compra"
    etiqueta_buscar = None
    campo_activo = "activo"

    @classmethod
    def as_view(cls, **initkwargs):
        return requiere_permiso(cls.vista)(super().as_view(**initkwargs))

    # Datos

    def get_queryset(self):
        qs = self.modelo.objects.filter(**{self.campo_activo: True})
        return filtrar_por_texto(qs, self.texto_busqueda(), self.campos_busqueda)

    def texto_busqueda(self):
        return self.request.GET.get("q", "").strip()

    def get_objeto(self):
        pk = self.kwargs.get("pk")
        if pk is None:
            return None
        return get_object_or_404(self.modelo, pk=pk, **{self.campo_activo: True})

    def get_form_kwargs(self, objeto):
        return {"instance": objeto}

    def contexto_extra(self):
        return {}

    def mensaje_guardado(self, objeto, creado):
        nombre = self.modelo._meta.verbose_name.capitalize()
        return f"{nombre} {'creado' if creado else 'guardado'}: {objeto}."

    def despues_de_guardar(self, objeto, creado):
        return redirect(self.url_lista)

    # Permisos

    def accion(self, objeto):
        return "editar" if objeto else "crear"

    # HTTP

    def get(self, request, pk=None):
        objeto = self.get_objeto()
        accion = self.accion(objeto)
        if objeto and not puede(request.user, self.vista, accion):
            raise PermissionDenied
        form = None
        if puede(request.user, self.vista, accion):
            form = self.form_class(**self.get_form_kwargs(objeto))
        return self.mostrar(objeto, form)

    def post(self, request, pk=None):
        objeto = self.get_objeto()
        if not puede(request.user, self.vista, self.accion(objeto)):
            raise PermissionDenied
        form = self.form_class(request.POST, **self.get_form_kwargs(objeto))
        if not form.is_valid():
            return self.mostrar(objeto, form)
        if isinstance(form.instance, Auditable):
            form.instance.registrar_autor(request.user)
        guardado = form.save()
        creado = objeto is None
        messages.success(request, self.mensaje_guardado(guardado, creado))
        return self.despues_de_guardar(guardado, creado)

    def mostrar(self, objeto, form):
        usuario = self.request.user
        contexto = {
            "objetos": self.get_queryset(),
            "objeto": objeto,
            "form": form,
            "q": self.texto_busqueda(),
            "url_lista": reverse(self.url_lista),
            "url_editar": self.url_editar,
            "url_eliminar": self.url_eliminar,
            "url_busqueda": reverse(self.url_busqueda) if self.url_busqueda else "",
            "singular": self.singular,
            "texto_nuevo": self.texto_nuevo or f"Nuevo {self.singular}",
            "consulta_lista": "",  # parámetros que conservan los enlaces de vuelta a la lista (p. ej. ?mes=)
            "etiqueta_buscar": self.etiqueta_buscar or f"Buscar {self.singular}…",
            # En tablet y móvil el formulario es una hoja: se abre sola al editar o si hay errores.
            "abrir_form": bool(objeto or (form is not None and form.is_bound) or "nuevo" in self.request.GET),
            **{
                f"puede_{accion}": accion in PERMISOS[self.vista] and puede(usuario, self.vista, accion)
                for accion in ("crear", "editar", "eliminar")
            },
            **self.contexto_extra(),
        }
        return render(self.request, self.plantilla, contexto)


def vista_eliminar(modelo, vista, url_lista, por_mes=False):
    """Borrado lógico: el registro sale de listas y buscadores, pero el histórico queda intacto.

    Con `por_mes`, vuelve a la lista del mes del registro (Compras, Gastos).
    """

    @require_POST
    @requiere_permiso(vista, "eliminar")
    def eliminar(request, pk):
        objeto = get_object_or_404(modelo, pk=pk, activo=True)
        objeto.activo = False
        objeto.registrar_autor(request.user)
        objeto.save(update_fields=["activo", "actualizado_por", "actualizado_en"])
        nombre = modelo._meta.verbose_name.capitalize()
        messages.success(request, f"{nombre} eliminado: {objeto}.")
        if por_mes:
            return redirect(f"{reverse(url_lista)}?mes={objeto.fecha:%Y-%m}")
        return redirect(url_lista)

    return eliminar
