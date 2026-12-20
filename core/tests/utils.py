from itertools import count

from usuarios.models import Usuario

_documentos = count(1000001)


def crear_usuario(rol, correo=None, documento=None, **campos):
    """Usuario de prueba con datos inventados. Entra con su documento."""
    campos.setdefault("nombre", f"Prueba {rol.title()}")
    campos.setdefault("email", correo or f"{rol.lower()}@ejemplo.test")
    return Usuario.objects.create_user(
        documento or str(next(_documentos)), password="clave-de-prueba-123", rol=rol, **campos
    )
