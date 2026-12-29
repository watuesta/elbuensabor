"""Las piezas de una guía de Ayuda y cómo se filtran según el rol. El contenido está en `guias.py`."""

import json
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from pathlib import Path

from django.utils.text import slugify

from core.permisos import IN, MENU_POR_VISTA, puede

PRIMEROS_PASOS = "primeros_pasos"  # la única guía que no es un módulo del menú: la ven todos los roles


@lru_cache(maxsize=1)
def medidas():
    """Ancho y alto de cada imagen (lo escribe herramientas/ayuda/capturar.py): evita saltos al cargar."""
    return json.loads((Path(__file__).parent / "medidas.json").read_text())


@dataclass(frozen=True)
class Captura:
    """Una imagen de `static/ayuda/`, sin la extensión: «despachos/agregar»."""

    archivo: str
    alt: str
    celular: bool = False  # existe también «<archivo>-celular», que se muestra en pantallas angostas
    animacion: bool = False  # existe también «<archivo>-animacion»
    info: "Captura | None" = None  # la que ve el rol Info, si su pantalla es distinta

    @staticmethod
    def _imagen(nombre):
        ancho, alto = medidas().get(nombre, (None, None))
        return {"ruta": f"ayuda/{nombre}.webp", "ancho": ancho, "alto": alto}

    @cached_property
    def imagen(self):
        return self._imagen(self.archivo)

    @cached_property
    def imagen_celular(self):
        return self._imagen(f"{self.archivo}-celular") if self.celular else None

    @cached_property
    def imagen_animacion(self):
        return self._imagen(f"{self.archivo}-animacion") if self.animacion else None

    @property
    def nombres(self):
        """Todos los archivos que usa, para comprobar que existen."""
        sufijos = [""] + ["-celular"] * self.celular + ["-animacion"] * self.animacion
        return [self.archivo + sufijo for sufijo in sufijos]


@dataclass(frozen=True)
class Paso:
    texto: str  # **entre asteriscos** va en negrita
    captura: Captura | None = None
    permiso: tuple[str, str] | None = None  # (vista, acción) de core/permisos.py


@dataclass(frozen=True)
class Tarea:
    titulo: str
    pasos: tuple[Paso, ...]
    permiso: tuple[str, str] | None = None
    nota: str = ""
    intro: str = ""

    @property
    def ancla(self):
        return slugify(self.titulo)


@dataclass(frozen=True)
class Guia:
    vista: str
    resumen: str
    tareas: tuple[Tarea, ...]

    @property
    def slug(self):
        return self.vista.replace("_", "-")

    @property
    def entrada(self):
        return MENU_POR_VISTA.get(self.vista)

    @property
    def titulo(self):
        return self.entrada.etiqueta if self.entrada else "Primeros pasos"

    def visible_para(self, usuario):
        return self.vista == PRIMEROS_PASOS or puede(usuario, self.vista)

    def para(self, usuario):
        """La misma guía solo con las tareas, los pasos y las imágenes que le corresponden al usuario."""

        def permitido(parte):
            return parte.permiso is None or puede(usuario, *parte.permiso)

        def ajustar(paso):
            captura = paso.captura
            return replace(paso, captura=captura.info) if captura and captura.info and usuario.rol == IN else paso

        tareas = []
        for tarea in filter(permitido, self.tareas):
            pasos = tuple(ajustar(paso) for paso in tarea.pasos if permitido(paso))
            if pasos:
                tareas.append(replace(tarea, pasos=pasos))
        return replace(self, tareas=tuple(tareas))
