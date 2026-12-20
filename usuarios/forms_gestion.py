from django import forms

from .models import Usuario, normalizar_documento


class UsuarioForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ["nombre", "documento", "email", "rol", "is_active"]
        labels = {"is_active": "Activo"}
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": "Nombre del usuario"}),
            "documento": forms.TextInput(attrs={"placeholder": "Ej.: 1234567890", "inputmode": "numeric", "autocomplete": "off"}),
            "email": forms.EmailInput(attrs={"placeholder": "correo@ejemplo.com"}),
        }

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        # Se puede escribir con puntos o espacios; el modelo valida 5 a 15 dígitos ya normalizados.
        self.fields["documento"].max_length = 25
        self.fields["documento"].validators = []
        self.fields["documento"].widget.attrs["maxlength"] = "25"
        self.fields["rol"].choices = Usuario.Rol.choices  # sin la opción vacía
        if self.instance.pk is None:
            self.fields["rol"].initial = Usuario.Rol.GESTION
            self.fields["is_active"].initial = True

    def clean_documento(self):
        return normalizar_documento(self.cleaned_data.get("documento"))

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower() or None

    def clean(self):
        datos = super().clean()
        # Que el Super admin no se quede por fuera de la gestión de usuarios.
        if self.editor is not None and self.instance.pk == self.editor.pk:
            if datos.get("rol") != Usuario.Rol.SUPER_ADMIN or not datos.get("is_active"):
                raise forms.ValidationError("No puedes quitarte el rol de Super admin ni desactivarte.")
        return datos

    def save(self, commit=True):
        usuario = super().save(commit=False)
        if usuario.pk is None:
            # La contraseña la crea el usuario con el enlace de un solo uso.
            usuario.set_unusable_password()
        if usuario.rol != Usuario.Rol.SUPER_ADMIN:
            # El admin de Django es solo para Super admin: si pierde el rol, pierde ese acceso.
            usuario.is_staff = False
            usuario.is_superuser = False
        if commit:
            usuario.save()
        return usuario
