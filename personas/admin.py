from django.contrib import admin

from core.admin import AuditableAdmin

from .models import Cliente, Empleado

@admin.register(Empleado)
class EmpleadoAdmin(AuditableAdmin):
    list_display = ["pk", "nombre_completo", "celular", "porcentaje_ganancia", "activo"]
    list_filter = ["activo"]
    search_fields = ["primer_nombre", "primer_apellido"]


@admin.register(Cliente)
class ClienteAdmin(AuditableAdmin):
    list_display = ["pk", "nombre_completo", "telefono", "nombre_negocio", "activo"]
    list_filter = ["activo"]
    search_fields = ["primer_nombre", "primer_apellido", "nombre_negocio"]
