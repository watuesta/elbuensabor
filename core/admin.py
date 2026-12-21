from django.contrib import admin


class AuditableAdmin(admin.ModelAdmin):
    """En el admin de Django también queda quién creó o editó cada registro."""

    readonly_fields = ["creado_por", "creado_en", "actualizado_por", "actualizado_en"]

    def save_model(self, request, obj, form, change):
        obj.registrar_autor(request.user)
        super().save_model(request, obj, form, change)
