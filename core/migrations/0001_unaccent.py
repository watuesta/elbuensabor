from django.contrib.postgres.operations import UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):
    """Extensión de PostgreSQL para buscar sin importar tildes ("Gomez" encuentra "Gómez")."""

    dependencies = []
    operations = [UnaccentExtension()]
