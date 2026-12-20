from django.conf import settings
from django.db import models


class Auditable(models.Model):
    """Base de los modelos que guardan quién y cuándo los creó o editó."""

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
        verbose_name="creado por",
    )
    creado_en = models.DateTimeField("creado en", auto_now_add=True)
    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
        verbose_name="actualizado por",
    )
    actualizado_en = models.DateTimeField("actualizado en", auto_now=True)

    class Meta:
        abstract = True

    def registrar_autor(self, usuario):
        """Marca al usuario como autor de la creación o de la última edición."""
        if self._state.adding:
            self.creado_por = usuario
        else:
            self.actualizado_por = usuario
