from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.codigos import ConCodigo
from core.models import Auditable

from .direcciones import url_busqueda, validar_enlace_maps


class Persona(Auditable):
    """Nombres al estilo colombiano: dos nombres y dos apellidos, los segundos opcionales."""

    primer_nombre = models.CharField("primer nombre", max_length=60)
    segundo_nombre = models.CharField("segundo nombre", max_length=60, blank=True)
    primer_apellido = models.CharField("primer apellido", max_length=60)
    segundo_apellido = models.CharField("segundo apellido", max_length=60, blank=True)
    activo = models.BooleanField("activo", default=True)

    CAMPOS_NOMBRE = ("primer_nombre", "segundo_nombre", "primer_apellido", "segundo_apellido")

    class Meta:
        abstract = True

    def __str__(self):
        return self.nombre_completo

    @property
    def nombre_completo(self):
        return " ".join(getattr(self, campo) for campo in self.CAMPOS_NOMBRE if getattr(self, campo))

    @property
    def nombre_pila(self):
        """Solo los nombres, sin apellidos: «Juan Carlos»."""
        return " ".join(filter(None, [self.primer_nombre, self.segundo_nombre]))

    @property
    def iniciales(self):
        palabras = self.nombre_completo.split()
        return "".join(p[0] for p in palabras[:2]).upper()

    def clean(self):
        super().clean()
        for campo in self.CAMPOS_NOMBRE:
            setattr(self, campo, " ".join((getattr(self, campo) or "").split()))


class Empleado(ConCodigo, Persona):
    class Tipo(models.TextChoices):
        # Los repartidores salen con despachos y ganan comisión (se les paga en Entregas).
        # Los de producción trabajan en la fábrica y se les paga por Nómina.
        REPARTIDOR = "REPARTIDOR", "Repartidor"
        PRODUCCION = "PRODUCCION", "Producción"

    # Apodo de cariño («Memín»): opcional, se busca igual que el nombre y se muestra como pastilla.
    apodo = models.CharField("apodo", max_length=40, blank=True)
    tipo = models.CharField("tipo de empleado", max_length=10, choices=Tipo.choices, default=Tipo.REPARTIDOR)
    celular = models.CharField("celular", max_length=20)
    fecha_nacimiento = models.DateField("fecha de nacimiento", null=True, blank=True)
    # Comisión del repartidor (los de producción quedan en 0). Al crear el empleado lo escribe quien
    # lo registra; después solo Admin y Super admin lo cambian. Cada cuenta guarda el porcentaje que se le aplicó,
    # así que cambiarlo no recalcula comisiones pasadas.
    porcentaje_ganancia = models.DecimalField(
        "porcentaje de ganancia",
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )

    class Meta:
        verbose_name = "empleado"
        verbose_name_plural = "empleados"
        ordering = ["pk"]

    @property
    def es_repartidor(self):
        return self.tipo == self.Tipo.REPARTIDOR

    @property
    def nombre_con_apodo(self):
        """Para textos planos (reportes, alertas): «Carlos Rodríguez (Memín)»."""
        return f"{self.nombre_completo} ({self.apodo})" if self.apodo else self.nombre_completo

    def clean(self):
        super().clean()
        self.apodo = " ".join((self.apodo or "").split())


class FormatoDireccion(models.TextChoices):
    NOMENCLATURA = "NOMENCLATURA", "Con nomenclatura"
    SIN_NOMENCLATURA = "SIN_NOMENCLATURA", "Sin nomenclatura"


class TipoVia(models.TextChoices):
    CALLE = "CALLE", "Calle"
    CARRERA = "CARRERA", "Carrera"
    AVENIDA = "AVENIDA", "Avenida"
    AVENIDA_CALLE = "AVENIDA_CALLE", "Avenida Calle"
    AVENIDA_CARRERA = "AVENIDA_CARRERA", "Avenida Carrera"
    DIAGONAL = "DIAGONAL", "Diagonal"
    TRANSVERSAL = "TRANSVERSAL", "Transversal"
    CIRCULAR = "CIRCULAR", "Circular"
    AUTOPISTA = "AUTOPISTA", "Autopista"


class Sector(models.TextChoices):
    SUR = "SUR", "Sur"
    ESTE = "ESTE", "Este"


class Cliente(ConCodigo, Persona):
    telefono = models.CharField("número de teléfono", max_length=20, blank=True)
    nombre_negocio = models.CharField("nombre del negocio", max_length=120, blank=True)
    formato_direccion = models.CharField("formato de dirección", max_length=16, choices=FormatoDireccion.choices, blank=True)
    via_tipo = models.CharField("tipo de vía", max_length=20, choices=TipoVia.choices, blank=True)
    via_numero = models.CharField("número", max_length=30, blank=True)
    via_numero_sector = models.CharField("Sur o Este del número", max_length=4, choices=Sector.choices, blank=True)
    via_cruce = models.CharField("cruce", max_length=20, blank=True)
    via_cruce_sector = models.CharField("Sur o Este del cruce", max_length=4, choices=Sector.choices, blank=True)
    via_placa = models.CharField("placa", max_length=20, blank=True)
    via_placa_sector = models.CharField("Sur o Este de la placa", max_length=4, choices=Sector.choices, blank=True)
    complemento = models.CharField("local, piso o apartamento", max_length=80, blank=True)
    barrio = models.CharField("barrio o vereda", max_length=80, blank=True)
    municipio = models.CharField("municipio", max_length=60, blank=True)
    indicaciones = models.CharField("indicaciones para llegar", max_length=200, blank=True)
    enlace_maps = models.CharField("enlace de Google Maps", max_length=2000, blank=True, validators=[validar_enlace_maps])

    class Meta:
        verbose_name = "cliente"
        verbose_name_plural = "clientes"
        ordering = ["pk"]

    @property
    def _via(self):
        """«Calle 15 # 10-44 Sur»."""
        numero, cruce, placa = (
            " ".join(filter(None, [getattr(self, campo), getattr(self, f"get_{campo}_sector_display")()]))
            for campo in ("via_numero", "via_cruce", "via_placa")
        )
        return f"{self.get_via_tipo_display()} {numero} # {cruce}-{placa}"

    @property
    def direccion(self):
        """La dirección como se muestra; vacío si el cliente no tiene."""
        if self.formato_direccion == FormatoDireccion.NOMENCLATURA:
            partes = [self._via, self.complemento, self.barrio, self.municipio]
        elif self.formato_direccion == FormatoDireccion.SIN_NOMENCLATURA:
            partes = [self.complemento, self.barrio]
            if not any(partes):
                partes = ["Sin nomenclatura"]
            partes.append(self.municipio)
        else:
            return ""
        return ", ".join(filter(None, partes))

    @property
    def url_mapa(self):
        """El enlace pegado o una búsqueda en Google Maps; vacío si no hay con qué ubicarlo."""
        if not self.formato_direccion:
            return ""
        if self.enlace_maps:
            return self.enlace_maps
        # Sin el local o apartamento: suele confundir la búsqueda.
        via = self._via if self.formato_direccion == FormatoDireccion.NOMENCLATURA else ""
        if not via and not self.barrio:
            return ""  # solo con el municipio llevaría al centro de la ciudad, no donde el cliente
        return url_busqueda(", ".join(filter(None, [via, self.barrio, self.municipio, "Tolima", "Colombia"])))
