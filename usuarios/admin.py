from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import IngresoAdminForm
from .models import Usuario

admin.site.login_form = IngresoAdminForm


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ["nombre"]
    list_display = ["nombre", "documento", "rol", "is_active"]
    list_filter = ["rol", "is_active"]
    search_fields = ["nombre", "documento", "email"]
    fieldsets = [
        (None, {"fields": ["documento", "password"]}),
        ("Datos", {"fields": ["nombre", "email", "rol", "is_active"]}),
        ("Admin de Django", {"fields": ["is_staff", "is_superuser"]}),
        ("Fechas", {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [
        (None, {"classes": ["wide"], "fields": ["documento", "nombre", "rol", "password1", "password2"]}),
    ]
