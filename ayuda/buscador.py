"""El buscador de Ayuda: encuentra guías y tareas entre las que el usuario puede ver.

Se busca cada palabra en la tarea o en el nombre de su módulo, sin importar tildes, mayúsculas ni la
terminación: «cancelo pedidos» encuentra «Cancelar un pedido». Si nada tiene todas las palabras, salen las
tareas que más se parecen. `SINONIMOS` junta las palabras de la gente con las de la app.
"""

import re
import unicodedata
from dataclasses import dataclass

from django.utils.html import escape
from django.utils.safestring import mark_safe

from .modelo import Guia, Tarea

LARGO_MAXIMO = 100
LARGO_FRAGMENTO = 170
MAXIMO_PARECIDOS = 6

# Palabras que no dicen qué se busca: «cómo le pago a un empleado» → «pago empleado».
VACIAS = frozenset(
    "a al ante asi como con cual cuando cuanta cuantas cuanto cuantos de del desde donde el ella en es esta este hacer hago hacia "
    "hay la las le les lo los me mi mis necesito no para pero por puede puedo que quien quienes quiero se si sin sobre son su sus te "
    "tengo un una unas uno unos veo ver y ya yo".split()
)

# Cada grupo significa lo mismo al buscar. Son comienzos de palabra, sin tildes.
SINONIMOS = (
    ("elimin", "borr", "quit"),
    ("contrasen", "clave", "password"),
    ("credito", "fia", "fie", "fio", "deuda", "debe", "debi", "debo"),
    ("ganancia", "comision", "porcentaje"),
    ("repartidor", "vendedor", "domiciliario"),
    ("nomina", "sueldo", "salario", "quincena"),
    ("anticipo", "adelanto"),
    ("dinero", "plata", "efectivo"),
    ("parcial", "abono", "abona"),
    ("devol", "devuel"),
    ("celular", "telefono", "movil"),
    ("corregir", "corrig", "correc", "cambi", "edit", "edic", "modific"),
    ("crea", "cree", "creo", "agreg", "registr", "nuev"),
    ("excel", "descarg", "export"),
    ("imprim", "pdf"),
    ("pagar", "pago", "pague"),
    ("venta", "vender", "vendi", "vendo"),
    ("mapa", "direccion", "ubicacion"),
    ("salir", "sesion"),
)
TERMINACIONES = (
    "aciones", "acion", "iendo", "ando", "ados", "adas", "idos", "idas", "aron", "amos", "aste", "ado", "ada", "ido", "ida",
    "ar", "er", "ir", "an", "en", "es", "os", "as", "s", "a", "e", "i", "o",
)
_FINALES = "(?:" + "|".join(TERMINACIONES) + ")?"


@dataclass(frozen=True)
class Resultado:
    guia: Guia
    tarea: Tarea | None  # None: el resultado es la guía misma
    titulo: str
    fragmento: str
    completo: bool = True  # tiene todas las palabras buscadas


@dataclass(frozen=True)
class Palabra:
    exacta: re.Pattern  # lo escrito, aunque falte terminarlo
    patron: re.Pattern  # también otras terminaciones y sinónimos

    def puntos(self, plano):
        """2 si está como se escribió, 1 si está de otra forma, 0 si no está."""
        return 2 if self.exacta.search(plano) else int(bool(self.patron.search(plano)))


def sin_tildes(texto):
    """En minúsculas y sin tildes, letra por letra: cada posición sigue siendo la del texto original."""
    return "".join(unicodedata.normalize("NFD", letra)[0].lower()[:1] or letra for letra in texto)


def _raiz(palabra):
    for final in TERMINACIONES:
        if palabra.endswith(final) and len(palabra) - len(final) >= 4:
            return palabra[: -len(final)]
    return palabra


def _palabra(palabra):
    grupos = [
        # Lo que falta por escribir cuenta desde 4 letras, para no traer medio diccionario.
        g for g in SINONIMOS if any(palabra.startswith(s) or (len(palabra) >= 4 and s.startswith(palabra)) for s in g)
    ]
    opciones = [re.escape(palabra) + r"\w*", *(s + r"\w*" for g in grupos for s in g)]
    if not grupos:
        # Tras la raíz solo puede ir una terminación: «entrar» encuentra «entra», pero no «entrega».
        opciones.append(re.escape(_raiz(palabra)) + _FINALES + r"\b")
    return Palabra(re.compile(r"\b" + re.escape(palabra)), re.compile(r"\b(?:" + "|".join(opciones) + ")"))


def palabras_de(consulta):
    """Las palabras que dicen algo; vacío si todavía no hay nada que buscar («cómo», «de la», una letra)."""
    # NFC: lo pegado desde macOS puede traer la tilde como un carácter aparte.
    plano = sin_tildes(unicodedata.normalize("NFC", consulta[:LARGO_MAXIMO]))
    utiles = [p for p in re.findall(r"\w+", plano) if p not in VACIAS and len(p) > 1]
    return [_palabra(p) for p in dict.fromkeys(utiles)]


def _resaltar(texto, buscados):
    """El texto escapado, con <mark> en lo que coincide."""
    plano = sin_tildes(texto)
    marcas = sorted(m.span() for b in buscados for m in b.patron.finditer(plano))
    partes, fin = [], 0
    for inicio, final in marcas:
        if inicio < fin:
            continue
        partes += [escape(texto[fin:inicio]), "<mark>", escape(texto[inicio:final]), "</mark>"]
        fin = final
    return mark_safe("".join(partes) + escape(texto[fin:]))


def _recortar(texto, buscados):
    """Un pedazo del texto, sin cortar palabras, donde se vea la primera coincidencia."""
    if len(texto) <= LARGO_FRAGMENTO:
        return texto
    plano = sin_tildes(texto)
    primera = min((m.start() for b in buscados if (m := b.patron.search(plano))), default=0)
    inicio = 0 if primera < LARGO_FRAGMENTO - 40 else texto.rfind(" ", 0, primera - 50) + 1
    corte = texto[inicio : inicio + LARGO_FRAGMENTO]
    if inicio + LARGO_FRAGMENTO < len(texto):
        corte = corte.rsplit(" ", 1)[0] + "…"
    return ("…" if inicio else "") + corte


def _candidatos(guia):
    """Lo que se puede encontrar en una guía: ella misma (título y resumen) y cada una de sus tareas."""
    yield None, guia.titulo, [guia.resumen]
    for tarea in guia.tareas:
        textos = [t.replace("**", "") for t in (tarea.intro, *(p.texto for p in tarea.pasos), tarea.nota) if t]
        yield tarea, tarea.titulo, textos


def buscar(consulta, guias):
    """Los resultados, primero los que lo dicen en el título. `guias` ya filtradas con `Guia.para`."""
    buscadas = palabras_de(consulta)
    if not buscadas:
        return []
    encontrados = []
    for guia in guias:
        modulo = sin_tildes(guia.titulo)
        for tarea, titulo, textos in _candidatos(guia):
            plano, planos = sin_tildes(titulo), [sin_tildes(t) for t in textos]
            por_palabra = [
                5 * p.puntos(plano) + (2 * p.puntos(modulo) if tarea else 0) + max(p.puntos(t) for t in planos) for p in buscadas
            ]
            aciertos = sum(map(bool, por_palabra))
            if aciertos:
                encontrados.append((aciertos, sum(por_palabra), guia, tarea, titulo, textos, planos))
    mejor = max((e[0] for e in encontrados), default=0)
    completo = mejor == len(buscadas)
    elegidos = sorted((e for e in encontrados if e[0] == mejor), key=lambda e: -e[1])
    resultados = []
    for _, _, guia, tarea, titulo, textos, planos in elegidos if completo else elegidos[:MAXIMO_PARECIDOS]:
        # El texto donde más palabras coinciden; si solo coincide el título, el primero.
        i = max(range(len(textos)), key=lambda i: sum(bool(p.puntos(planos[i])) for p in buscadas))
        texto = _recortar(textos[i][0].upper() + textos[i][1:], buscadas)
        resultados.append(Resultado(guia, tarea, _resaltar(titulo, buscadas), _resaltar(texto, buscadas), completo))
    return resultados
