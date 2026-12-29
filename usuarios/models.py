from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower

from core.codigos import ConCodigo


def normalizar_documento(texto):
    """"1.234.567" o "1 234 567" -> "1234567". Solo se aceptan dígitos."""
    return "".join(str(texto or "").replace(".", "").split())


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, documento):
        # Se puede escribir con puntos o espacios: «1.234.567».
        return self.get(documento=normalizar_documento(documento))

    def _crear(self, documento, password, **campos):
        documento = normalizar_documento(documento)
        if not documento:
            raise ValueError("El número de documento es obligatorio.")
        email = campos.pop("email", None)
        usuario = self.model(documento=documento, email=self.normalize_email(email).lower() if email else None, **campos)
        if password:
            usuario.set_password(password)
        else:
            # Sin contraseña: la crea el usuario con el enlace de un solo uso.
            usuario.set_unusable_password()
        usuario.save(using=self._db)
        return usuario

    def create_user(self, documento, password=None, **campos):
        campos.setdefault("is_staff", False)
        campos.setdefault("is_superuser", False)
        if not campos.get("rol"):
            raise ValueError("El rol es obligatorio.")
        return self._crear(documento, password, **campos)

    def create_superuser(self, documento, password=None, **campos):
        campos.setdefault("rol", Usuario.Rol.SUPER_ADMIN)
        campos["is_staff"] = True
        campos["is_superuser"] = True
        return self._crear(documento, password, **campos)


class Usuario(ConCodigo, AbstractUser):
    """Usuario de la app. Entra con su número de documento y tiene un solo rol."""

    class Rol(models.TextChoices):
        SUPER_ADMIN = "SUPER_ADMIN", "Super admin"
        ADMIN = "ADMIN", "Admin"
        GESTION = "GESTION", "Gestión"
        INFO = "INFO", "Info"

    username = None
    first_name = None
    last_name = None
    nombre = models.CharField("nombre", max_length=150)
    documento = models.CharField(
        "número de documento",
        max_length=15,
        unique=True,
        validators=[RegexValidator(r"^\d{5,15}$", "Escribe solo los números del documento (entre 5 y 15).")],
        error_messages={"unique": "Ya existe un usuario con este número de documento."},
    )
    # Dato de contacto opcional: ya no sirve para entrar.
    email = models.EmailField("correo", null=True, blank=True)
    rol = models.CharField("rol", max_length=12, choices=Rol.choices)

    USERNAME_FIELD = "documento"
    REQUIRED_FIELDS = ["nombre"]

    objects = UsuarioManager()

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["nombre"]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                condition=models.Q(email__isnull=False),
                name="usuario_correo_unico_sin_mayusculas",
                violation_error_message="Ya existe un usuario con este correo.",
            )
        ]

    def __str__(self):
        return self.nombre or self.documento

    def clean_fields(self, exclude=None):
        # Antes de validar el formato: «12.345.678» es un documento válido.
        self.documento = normalizar_documento(self.documento)
        super().clean_fields(exclude=exclude)

    def clean(self):
        super().clean()
        self.documento = normalizar_documento(self.documento)
        self.email = (self.email or "").strip().lower() or None

    def save(self, *args, **kwargs):
        self.documento = normalizar_documento(self.documento)
        self.email = (self.email or "").strip().lower() or None
        super().save(*args, **kwargs)

    def get_full_name(self):
        return self.nombre

    def get_short_name(self):
        return self.nombre.split()[0] if self.nombre else self.documento

    @property
    def documento_provisional(self):
        """El que puso la migración 0003 a los usuarios que ya existían: su id con 5 dígitos."""
        return self.pk is not None and self.documento == f"{self.pk:05d}"

    @property
    def iniciales(self):
        """Primera letra de las dos primeras palabras del nombre: «William Atuesta» -> WA."""
        # Un guion o un paréntesis suelto no es una inicial: «Pedro - Domicilios» -> PD.
        letras = [p[0] for p in self.nombre.split() if p[0].isalnum()]
        return "".join(letras[:2]).upper() or self.documento[:1]

    @property
    def firma(self):
        """Texto de autoría que muestra la UI: "Will · Super admin"."""
        return f"{self} · {self.get_rol_display()}"


class IntentoFallido(models.Model):
    """Una contraseña equivocada (ver usuarios/intentos.py). No guarda la contraseña ni la IP."""

    documento = models.CharField("número de documento", max_length=15, db_index=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "intento fallido"
        verbose_name_plural = "intentos fallidos"
