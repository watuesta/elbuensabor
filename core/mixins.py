from .permisos import requiere_permiso


class PermisoMixin:
    """Para vistas basadas en clases: `permiso = ("productos", "ver")`."""

    permiso = None

    @classmethod
    def as_view(cls, **initkwargs):
        if cls.permiso is None:
            raise AttributeError(f"{cls.__name__} debe definir `permiso`.")
        return requiere_permiso(*cls.permiso)(super().as_view(**initkwargs))


class AuditableMixin:
    """Para CreateView/UpdateView de modelos Auditable: guarda el autor del cambio."""

    def form_valid(self, form):
        form.instance.registrar_autor(self.request.user)
        return super().form_valid(form)
