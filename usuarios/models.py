from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, email):
        # El correo no distingue mayúsculas al iniciar sesión.
        return self.get(email__iexact=email)

    def _crear(self, email, password, **campos):
        if not email:
            raise ValueError("El correo es obligatorio.")
        usuario = self.model(email=self.normalize_email(email).lower(), **campos)
        if password:
            usuario.set_password(password)
        else:
            # Sin contraseña: la crea el usuario con el enlace de un solo uso.
            usuario.set_unusable_password()
        usuario.save(using=self._db)
        return usuario

    def create_user(self, email, password=None, **campos):
        campos.setdefault("is_staff", False)
        campos.setdefault("is_superuser", False)
        if not campos.get("rol"):
            raise ValueError("El rol es obligatorio.")
        return self._crear(email, password, **campos)

    def create_superuser(self, email, password=None, **campos):
        campos.setdefault("rol", Usuario.Rol.SUPER_ADMIN)
        campos["is_staff"] = True
        campos["is_superuser"] = True
        return self._crear(email, password, **campos)


class Usuario(AbstractUser):
    """Usuario de la app. Entra con su correo y tiene un solo rol."""

    class Rol(models.TextChoices):
        SUPER_ADMIN = "SUPER_ADMIN", "Super admin"
        ADMIN = "ADMIN", "Admin"
        GESTION = "GESTION", "Gestión"
        INFO = "INFO", "Info"

    username = None
    first_name = None
    last_name = None
    nombre = models.CharField("nombre", max_length=150)
    email = models.EmailField(
        "correo", unique=True, error_messages={"unique": "Ya existe un usuario con este correo."}
    )
    rol = models.CharField("rol", max_length=12, choices=Rol.choices)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["nombre"]

    objects = UsuarioManager()

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["nombre"]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="usuario_correo_unico_sin_mayusculas",
                violation_error_message="Ya existe un usuario con este correo.",
            )
        ]

    def __str__(self):
        return self.nombre or self.email

    def clean(self):
        super().clean()
        self.email = (self.email or "").lower()

    def save(self, *args, **kwargs):
        self.email = self.email.lower()
        super().save(*args, **kwargs)

    def get_full_name(self):
        return self.nombre

    def get_short_name(self):
        return self.nombre.split()[0] if self.nombre else self.email

    @property
    def inicial(self):
        return (self.nombre or self.email)[:1].upper()

    @property
    def firma(self):
        """Texto de autoría que muestra la UI: "Will · Super admin"."""
        return f"{self} · {self.get_rol_display()}"
