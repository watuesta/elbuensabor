"""Enlace de un solo uso para que un usuario cree (o vuelva a crear) su contraseña.

No hay correo: el Super admin copia el enlace y se lo manda al usuario. El token deja de
servir en cuanto se usa, porque depende del hash de la contraseña, o cuando vence
(settings.PASSWORD_RESET_TIMEOUT).
"""

from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def enlace_crear_contrasena(request, usuario):
    ruta = reverse(
        "crear_contrasena",
        kwargs={
            "uidb64": urlsafe_base64_encode(force_bytes(usuario.pk)),
            "token": default_token_generator.make_token(usuario),
        },
    )
    return request.build_absolute_uri(ruta)
