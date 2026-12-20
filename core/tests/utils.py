from usuarios.models import Usuario


def crear_usuario(rol, correo=None, **campos):
    """Usuario de prueba con datos inventados."""
    correo = correo or f"{rol.lower()}@ejemplo.test"
    campos.setdefault("nombre", f"Prueba {rol.title()}")
    return Usuario.objects.create_user(correo, password="clave-de-prueba-123", rol=rol, **campos)
