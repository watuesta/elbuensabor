from django import forms

from .models import Usuario


class UsuarioForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ["nombre", "email", "rol", "is_active"]
        labels = {"is_active": "Activo"}
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": "Nombre del usuario"}),
            "email": forms.EmailInput(attrs={"placeholder": "correo@ejemplo.com"}),
        }

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.editor = editor
        self.fields["rol"].choices = Usuario.Rol.choices  # sin la opción vacía
        if self.instance.pk is None:
            self.fields["rol"].initial = Usuario.Rol.GESTION
            self.fields["is_active"].initial = True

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
