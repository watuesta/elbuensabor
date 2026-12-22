"""Vista base de las pantallas de catálogo: lista con buscador, y popup para crear y editar.

Productos, Empleados, Clientes, Usuarios y Finanzas comparten la misma forma (mockups 07–10):
- GET  /<lista>/                 lista
- GET  /<lista>/?nuevo=1         popup "Nuevo …" (si el rol puede crear)
- POST /<lista>/                 crea
- GET  /<lista>/<pk>/editar/     popup con el registro (si el rol puede editar)
- POST /<lista>/<pk>/editar/     guarda
- POST /<lista>/<pk>/eliminar/   borrado lógico (activo = False)
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.forms import RadioSelect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.decorators.http import require_POST

from .busqueda import filtrar_por_texto
from .models import Auditable
from .permisos import PERMISOS, puede, requiere_permiso
from .popups import redirigir, render_popup


class CatalogoView(View):
    vista = None  # clave en core.permisos.PERMISOS
    modelo = None
    form_class = None
    plantilla = None
    plantilla_form = None  # popup; extiende componentes/catalogo_popup.html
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
        """Lo propio de la lista (KPIs, filtros…)."""
        return {}

    def contexto_form(self, form):
        """Lo que necesita el popup además del formulario."""
        return {}

    def titulo_nuevo(self):
        return self.texto_nuevo or f"Nuevo {self.singular}"

    def url_volver(self, objeto):
        """Adónde vuelve la ficha cuando se abre como página."""
        return reverse(self.url_lista)

    def mensaje_guardado(self, objeto, creado):
        nombre = self.modelo._meta.verbose_name.capitalize()
        return f"{nombre} {objeto.codigo} {'creado' if creado else 'guardado'}: {objeto}."

    def despues_de_guardar(self, objeto, creado):
        return redirigir(self.request, self.url_lista)

    # Permisos

    def accion(self, objeto):
        return "editar" if objeto else "crear"

    def exigir(self, objeto):
        if not puede(self.request.user, self.vista, self.accion(objeto)):
            raise PermissionDenied

    # HTTP

    def get(self, request, pk=None):
        objeto = self.get_objeto()
        if objeto is None and "nuevo" not in request.GET:
            return self.mostrar_lista()
        self.exigir(objeto)
        return self.mostrar_form(objeto, self.form_class(**self.get_form_kwargs(objeto)))

    def post(self, request, pk=None):
        objeto = self.get_objeto()
        self.exigir(objeto)
        form = self.form_class(request.POST, **self.get_form_kwargs(objeto))
        if not form.is_valid():
            return self.mostrar_form(objeto, form)
        if isinstance(form.instance, Auditable):
            form.instance.registrar_autor(request.user)
        guardado = form.save()
        creado = objeto is None
        messages.success(request, self.mensaje_guardado(guardado, creado))
        return self.despues_de_guardar(guardado, creado)

    def mostrar_form(self, objeto, form):
        """Popup de crear o editar; sin JavaScript, la misma ficha como página."""
        enfocar = campo_a_enfocar(form)
        contexto = {
            "objeto": objeto,
            "form": form,
            "singular": self.singular,
            "texto_nuevo": self.titulo_nuevo(),
            "url_form": reverse(self.url_editar, args=[objeto.pk]) if objeto else reverse(self.url_lista),
            "volver": self.url_volver(objeto),
            f"enfocar_{enfocar}": True,
            **self.contexto_form(form),
        }
        return render_popup(self.request, self.plantilla_form, contexto)

    def mostrar_lista(self):
        usuario = self.request.user
        contexto = {
            "objetos": self.get_queryset(),
            "q": self.texto_busqueda(),
            "url_lista": reverse(self.url_lista),
            "url_nuevo": f"{reverse(self.url_lista)}?nuevo=1",
            "url_editar": self.url_editar,
            "url_eliminar": self.url_eliminar,
            "url_busqueda": reverse(self.url_busqueda) if self.url_busqueda else "",
            "singular": self.singular,
            "texto_nuevo": self.titulo_nuevo(),
            "consulta_lista": "",  # parámetros que conservan los enlaces de vuelta a la lista (p. ej. ?mes=)
            "etiqueta_buscar": self.etiqueta_buscar or f"Buscar {self.singular}…",
            **{
                f"puede_{accion}": accion in PERMISOS[self.vista] and puede(usuario, self.vista, accion)
                for accion in ("crear", "editar", "eliminar")
            },
            **self.contexto_extra(),
        }
        return render(self.request, self.plantilla, contexto)


def campo_a_enfocar(form):
    """El primer campo del formulario, sin contar radios. Con errores no: catalogo_popup.html va al primero con error.

    Los campos normales reciben `autofocus`; los combobox (ocultos) lo leen de `enfocar_<campo>`.
    """
    if form.is_bound:
        return ""
    nombre = next((n for n, c in form.fields.items() if not c.disabled and not isinstance(c.widget, RadioSelect)), "")
    if nombre and not form.fields[nombre].widget.is_hidden:
        form.fields[nombre].widget.attrs["autofocus"] = True
    return nombre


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
