from django.contrib import admin

from core.admin import AuditableAdmin

from .models import Producto


@admin.register(Producto)
class ProductoAdmin(AuditableAdmin):
    list_display = ["pk", "nombre", "tipo", "unidad", "costo_unitario", "activo"]
    list_filter = ["tipo", "activo"]
    search_fields = ["nombre"]
