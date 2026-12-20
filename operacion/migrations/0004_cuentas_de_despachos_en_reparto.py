from django.db import migrations


def crear_cuentas(apps, schema_editor):
    """Los despachos que ya salieron antes de existir Entregas también necesitan su cuenta del día."""
    Despacho = apps.get_model("operacion", "Despacho")
    CuentaDia = apps.get_model("operacion", "CuentaDia")
    for despacho in Despacho.objects.filter(estado="EN_REPARTO", cuenta__isnull=True):
        CuentaDia.objects.create(despacho=despacho, creado_por_id=despacho.despachado_por_id or despacho.creado_por_id)


class Migration(migrations.Migration):
    dependencies = [("operacion", "0003_entregas")]

    operations = [migrations.RunPython(crear_cuentas, migrations.RunPython.noop)]
