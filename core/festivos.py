"""Festivos de Colombia, calculados con la librería `holidays` (ya aplica la Ley Emiliani)."""

from functools import lru_cache

import holidays


@lru_cache(maxsize=16)
def festivos_del_anio(anio):
    """{fecha: nombre} de los festivos de Colombia en ese año."""
    return dict(holidays.Colombia(years=anio, language="es"))


def nombre_festivo(fecha):
    """Nombre del festivo, o None si la fecha no es festiva."""
    return festivos_del_anio(fecha.year).get(fecha)


def es_festivo(fecha):
    return nombre_festivo(fecha) is not None


def festivos_entre(inicio, fin):
    """{fecha: nombre} de los festivos entre dos fechas, ambas incluidas."""
    resultado = {}
    for anio in range(inicio.year, fin.year + 1):
        for fecha, nombre in festivos_del_anio(anio).items():
            if inicio <= fecha <= fin:
                resultado[fecha] = nombre
    return dict(sorted(resultado.items()))
