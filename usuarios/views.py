from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from core.busqueda import filtrar_por_texto
from core.catalogo import CatalogoView
from core.permisos import requiere_permiso

from . import intentos
from .enlaces import enlace_crear_contrasena
from .forms_gestion import UsuarioForm
from .models import Usuario

CLAVE_ENLACE = "enlace_nuevo"
ESTADOS = {"activos": True, "inactivos": False}


def _guardar_enlace(request, usuario):
    """El enlace se muestra una sola vez, en la siguiente página."""
    request.session[CLAVE_ENLACE] = {"usuario": str(usuario), "url": enlace_crear_contrasena(request, usuario)}


class UsuariosView(CatalogoView):
    vista = "usuarios"
    modelo = Usuario
    form_class = UsuarioForm
    plantilla = "usuarios/usuarios.html"
    plantilla_form = "usuarios/usuario_form.html"
    campos_busqueda = ("nombre", "documento", "email")
    url_lista = "usuarios"
    url_editar = "usuario_editar"
    url_busqueda = "buscar_usuarios"
    singular = "usuario"

    def estado(self):
        estado = self.request.GET.get("estado", "activos")
        return estado if estado in ESTADOS or estado == "todos" else "activos"

    def get_queryset(self):
        qs = Usuario.objects.all()
        if self.estado() in ESTADOS:
            qs = qs.filter(is_active=ESTADOS[self.estado()])
        return filtrar_por_texto(qs, self.texto_busqueda(), self.campos_busqueda)

    def get_objeto(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(Usuario, pk=pk) if pk is not None else None

    def get_form_kwargs(self, objeto):
        return {**super().get_form_kwargs(objeto), "editor": self.request.user}

    def mensaje_guardado(self, objeto, creado):
        return f"Usuario {objeto.codigo} {'creado' if creado else 'guardado'}: {objeto}."

    def despues_de_guardar(self, objeto, creado):
        if creado:
            _guardar_enlace(self.request, objeto)
        return super().despues_de_guardar(objeto, creado)

    def contexto_extra(self):
        activos = Usuario.objects.filter(is_active=True)
        roles_en_uso = set(activos.values_list("rol", flat=True))
        return {
            "total_activos": activos.count(),
            "roles_en_uso": ", ".join(label for valor, label in Usuario.Rol.choices if valor in roles_en_uso),
            "estado": self.estado(),
            "bloqueados": intentos.bloqueados(Usuario.objects.values_list("documento", flat=True)),
            "enlace_nuevo": self.request.session.pop(CLAVE_ENLACE, None),
            "roles": Usuario.Rol,
            "provisionales": [u for u in Usuario.objects.filter(documento__regex=r"^\d{5}$") if u.documento_provisional],
        }


@requiere_permiso("usuarios", "ver")
def buscar_usuarios(request):
    usuarios = filtrar_por_texto(Usuario.objects.all(), request.GET.get("q", ""), ("nombre", "documento", "email"))
    resultados = [
        {"id": u.pk, "texto": str(u), "detalle": f"Doc. {u.documento} · {u.get_rol_display()}", "iniciales": u.iniciales}
        for u in usuarios[:10]
    ]
    return JsonResponse({"resultados": resultados})


@require_POST
@requiere_permiso("usuarios", "desactivar")
def desactivar_usuario(request, pk):
    usuario = get_object_or_404(Usuario, pk=pk, is_active=True)
    if usuario == request.user:
        messages.error(request, "No puedes desactivar tu propio usuario.")
    else:
        usuario.is_active = False
        usuario.save(update_fields=["is_active"])
        messages.success(request, f"Usuario desactivado: {usuario}. Ya no puede entrar.")
    return redirect("usuarios")


@require_POST
@requiere_permiso("usuarios", "editar")
def generar_enlace(request, pk):
    """Enlace nuevo para que el usuario cree o recupere su contraseña."""
    usuario = get_object_or_404(Usuario, pk=pk, is_active=True)
    _guardar_enlace(request, usuario)
    return redirect("usuarios")


@require_POST
@requiere_permiso("usuarios", "editar")
def desbloquear_usuario(request, pk):
    """Quita el bloqueo por intentos de ingreso sin esperar los 15 minutos."""
    usuario = get_object_or_404(Usuario, pk=pk)
    intentos.limpiar(usuario.documento)
    messages.success(request, f"Usuario desbloqueado: {usuario}. Ya puede intentar ingresar.")
    return redirect("usuarios")
