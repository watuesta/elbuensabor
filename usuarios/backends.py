from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied

from . import intentos


class BackendConLimite(ModelBackend):
    """El de Django más el límite de intentos. Por aquí pasan el ingreso de la app y /admin/."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        documento = username or kwargs.get("documento")
        if password is None or not intentos.es_documento(documento):
            return super().authenticate(request, username=username, password=password, **kwargs)
        with intentos.turno(documento):
            if intentos.minutos_de_bloqueo(documento):
                raise PermissionDenied  # ni con la contraseña correcta; tampoco alarga el bloqueo
            usuario = super().authenticate(request, username=username, password=password, **kwargs)
            if usuario:
                intentos.limpiar(documento)
            else:
                intentos.registrar_fallo(documento)
        return usuario
