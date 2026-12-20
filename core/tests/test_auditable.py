from types import SimpleNamespace

from django.test import SimpleTestCase

from core.models import Auditable


def registro(adding):
    """Objeto mínimo con el estado que usa Auditable.registrar_autor."""
    return SimpleNamespace(_state=SimpleNamespace(adding=adding), creado_por=None, actualizado_por=None)


class AuditableTests(SimpleTestCase):
    # La prueba con modelos reales llega en la Fase 2 (Producto, Empleado, Cliente).
    def test_al_crear_guarda_creado_por(self):
        cosa = registro(adding=True)
        Auditable.registrar_autor(cosa, "autor")
        self.assertEqual((cosa.creado_por, cosa.actualizado_por), ("autor", None))

    def test_al_editar_guarda_actualizado_por(self):
        cosa = registro(adding=False)
        cosa.creado_por = "autor"
        Auditable.registrar_autor(cosa, "editor")
        self.assertEqual((cosa.creado_por, cosa.actualizado_por), ("autor", "editor"))
