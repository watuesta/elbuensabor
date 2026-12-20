import django.core.validators
import django.db.models.functions.text
from django.db import migrations, models

import usuarios.models


def documento_provisional(apps, schema_editor):
    """Los usuarios que ya existían reciben un documento provisional (su id con 5 dígitos).

    El Super admin lo cambia por el real en la vista Usuarios.
    """
    Usuario = apps.get_model("usuarios", "Usuario")
    for usuario in Usuario.objects.filter(documento__isnull=True):
        usuario.documento = f"{usuario.pk:05d}"
        usuario.save(update_fields=["documento"])


class Migration(migrations.Migration):
    dependencies = [("usuarios", "0002_correo_unico_sin_mayusculas")]

    operations = [
        migrations.AlterModelManagers(name="usuario", managers=[("objects", usuarios.models.UsuarioManager())]),
        migrations.AddField(
            model_name="usuario",
            name="documento",
            field=models.CharField(max_length=15, null=True, verbose_name="número de documento"),
        ),
        migrations.RunPython(documento_provisional, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="usuario",
            name="documento",
            field=models.CharField(
                error_messages={"unique": "Ya existe un usuario con este número de documento."},
                max_length=15,
                unique=True,
                validators=[django.core.validators.RegexValidator("^\\d{5,15}$", "Escribe solo los números del documento (entre 5 y 15).")],
                verbose_name="número de documento",
            ),
        ),
        migrations.RemoveConstraint(model_name="usuario", name="usuario_correo_unico_sin_mayusculas"),
        migrations.AlterField(
            model_name="usuario",
            name="email",
            field=models.EmailField(blank=True, max_length=254, null=True, verbose_name="correo"),
        ),
        migrations.AddConstraint(
            model_name="usuario",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("email"),
                condition=models.Q(email__isnull=False),
                name="usuario_correo_unico_sin_mayusculas",
                violation_error_message="Ya existe un usuario con este correo.",
            ),
        ),
    ]
