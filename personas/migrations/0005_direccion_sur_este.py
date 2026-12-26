import re

from django.db import migrations, models

SECTORES = [("SUR", "Sur"), ("ESTE", "Este")]


def pasar_a_campos(apps, schema_editor):
    """«44 Sur» escrito en la casilla pasa al selector; un texto libre que quede se conserva.

    Solo se guardan los clientes que cambian, y sin tocar su fecha de última edición.
    """
    Cliente = apps.get_model("personas", "Cliente")
    for cliente in Cliente.objects.all():
        cambios = {}
        for campo in ("via_numero", "via_cruce", "via_placa"):
            escrito = re.match(r"^(.*\d.*?)\s*(?<![a-z])(sur|este)\.?$", getattr(cliente, campo), re.IGNORECASE)
            if escrito:
                cambios[campo] = escrito[1].strip("#- ")
                cambios[f"{campo}_sector"] = escrito[2].upper()
        # Un texto libre no se puede partir en vía y número con seguridad: se conserva entero,
        # como barrio (así se sigue viendo y buscando) o, si no cabe, como indicaciones.
        texto = cliente.direccion_negocio.strip()
        if not cliente.formato_direccion and texto:
            cambios["formato_direccion"] = "SIN_NOMENCLATURA"
            cambios["barrio" if len(texto) <= 80 else "indicaciones"] = texto
            cambios["municipio"] = "Ibagué"
        if cambios:
            Cliente.objects.filter(pk=cliente.pk).update(**cambios)


def campo_sector(nombre):
    return models.CharField(blank=True, choices=SECTORES, max_length=4, verbose_name=f"Sur o Este {nombre}")


class Migration(migrations.Migration):

    dependencies = [("personas", "0004_direccion_por_campos")]

    operations = [
        migrations.AddField("cliente", "via_numero_sector", campo_sector("del número")),
        migrations.AddField("cliente", "via_cruce_sector", campo_sector("del cruce")),
        migrations.AddField("cliente", "via_placa_sector", campo_sector("de la placa")),
        migrations.AlterField(
            "cliente",
            "complemento",
            models.CharField(blank=True, max_length=80, verbose_name="local, piso o apartamento"),
        ),
        migrations.RunPython(pasar_a_campos, migrations.RunPython.noop),
        migrations.RemoveField("cliente", "direccion_negocio"),
    ]
