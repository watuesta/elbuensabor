"""Límite de intentos de ingreso: MAXIMO contraseñas equivocadas seguidas bloquean el documento durante BLOQUEO.

Se cuenta por documento y no por IP: en el negocio todos salen por la misma, y un bloqueo por IP dejaría
por fuera a todo el equipo. Vive en la base porque los procesos de Gunicorn no comparten memoria.
"""

import math
import re
from contextlib import contextmanager
from datetime import timedelta

from django.db import connection, transaction
from django.db.models import Count, Max
from django.utils import timezone

from .models import IntentoFallido, normalizar_documento

MAXIMO = 5
BLOQUEO = timedelta(minutes=15)


def es_documento(documento):
    """Lo demás no se guarda: podría ser la contraseña escrita en el campo equivocado."""
    return bool(re.fullmatch(r"\d{5,15}", normalizar_documento(documento)))


@contextmanager
def turno(documento):
    """Los intentos de un mismo documento van de a uno: en paralelo no se pueden saltar el límite."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"ingreso:{normalizar_documento(documento)}"])
        yield


def _bloqueos(documentos):
    """{documento: cuándo se desbloquea} de los que están bloqueados."""
    filas = (
        IntentoFallido.objects.filter(documento__in=[normalizar_documento(d) for d in documentos])
        .values("documento")
        .annotate(cuantos=Count("id"), ultimo=Max("creado_en"))
        .filter(cuantos__gte=MAXIMO, ultimo__gt=timezone.now() - BLOQUEO)
    )
    return {fila["documento"]: fila["ultimo"] + BLOQUEO for fila in filas}


def bloqueados(documentos):
    return set(_bloqueos(documentos))


def minutos_de_bloqueo(documento):
    """Minutos que faltan (redondeados hacia arriba); 0 si no está bloqueado."""
    fin = _bloqueos([documento]).get(normalizar_documento(documento))
    return math.ceil((fin - timezone.now()).total_seconds() / 60) if fin else 0


def registrar_fallo(documento):
    documento = normalizar_documento(documento)
    ahora = timezone.now()
    IntentoFallido.objects.filter(creado_en__lt=ahora - timedelta(days=1)).delete()
    # Los de hace más de 15 minutos ya no cuentan (así, al vencer un bloqueo se empieza de cero).
    IntentoFallido.objects.filter(documento=documento, creado_en__lte=ahora - BLOQUEO).delete()
    IntentoFallido.objects.create(documento=documento)


def limpiar(documento):
    IntentoFallido.objects.filter(documento=normalizar_documento(documento)).delete()
