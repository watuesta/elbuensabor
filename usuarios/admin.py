from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ["nombre"]
    list_display = ["nombre", "email", "rol", "is_active"]
    list_filter = ["rol", "is_active"]
    search_fields = ["nombre", "email"]
    fieldsets = [
        (None, {"fields": ["email", "password"]}),
        ("Datos", {"fields": ["nombre", "rol", "is_active"]}),
        ("Admin de Django", {"fields": ["is_staff", "is_superuser"]}),
        ("Fechas", {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [
        (None, {"classes": ["wide"], "fields": ["email", "nombre", "rol", "password1", "password2"]}),
    ]
