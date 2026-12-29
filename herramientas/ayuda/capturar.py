"""Toma las capturas y animaciones de Ayuda y las guarda en static/ayuda/.

    python herramientas/ayuda/capturar.py                     # todas
    python herramientas/ayuda/capturar.py despachos entregas  # solo esas guías

Nunca toca la base de desarrollo: crea bases «elbuensabor_ayuda…» en el mismo PostgreSQL, las llena con
datos inventados, levanta la app en los puertos 8010 a 8012 y al final borra todo eso. Trabaja en tres
puestos a la vez y cada guía empieza con una copia limpia de los datos. Instrucciones en LEEME.md.
"""

import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[2]
SALIDA = RAIZ / "static" / "ayuda"
MEDIDAS = RAIZ / "ayuda" / "medidas.json"
PLANTILLA = "elbuensabor_ayuda_base"
PUESTOS = 3  # guías que se toman a la vez, cada puesto con su base, su contenedor y su puerto
ANCHO = 1280  # menú completo y letra legible al reducir la captura
ESCALA = 1.5  # nitidez de las capturas
ANCHO_ANIMACION = 960

MARCA = """(caja) => {
  document.getElementById('marca-ayuda')?.remove();
  if (!caja) return;
  const m = document.createElement('div');
  m.id = 'marca-ayuda';
  Object.assign(m.style, { position: 'fixed', zIndex: 9999, pointerEvents: 'none', left: caja.x - 6 + 'px', top: caja.y - 6 + 'px',
    width: caja.width + 12 + 'px', height: caja.height + 12 + 'px', border: '4px solid #D4A229', borderRadius: '14px',
    boxShadow: '0 0 0 2px #7A0E1D' });
  document.documentElement.append(m);
}"""

CURSOR = """([x, y, clic]) => {
  let c = document.getElementById('cursor-ayuda');
  if (!c) {
    c = document.createElement('div');
    c.id = 'cursor-ayuda';
    c.innerHTML = '<i></i><svg width="30" height="30" viewBox="0 0 24 24"><path d="M5 2l14 11-6.5 1L9 21z" fill="#fff" stroke="#3B0710" stroke-width="1.6" stroke-linejoin="round"/></svg>';
    Object.assign(c.style, { position: 'fixed', zIndex: 9999, pointerEvents: 'none' });
    Object.assign(c.firstChild.style, { position: 'absolute', left: '-14px', top: '-16px', width: '42px', height: '42px', borderRadius: '50%',
      border: '4px solid #D4A229', boxSizing: 'border-box' });
    document.documentElement.append(c);
  }
  c.style.left = x - 6 + 'px';
  c.style.top = y - 3 + 'px';
  c.firstChild.style.visibility = clic ? 'visible' : 'hidden';
}"""

# Este navegador muestra las fechas como mes/día. Solo durante la foto, se ven como en un equipo en español.
FECHAS_EN_ESPANOL = """() => {
  const icono = 'url("data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#2A1A17" stroke-width="2"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>') + '")';
  document.querySelectorAll('input[type=date], input[type=time]').forEach((i) => {
    const { type, value } = i, ancho = i.offsetWidth, estilo = i.getAttribute('style');
    let texto = type === 'date' ? 'dd/mm/aaaa' : '--:--';
    if (value && type === 'date') texto = value.split('-').reverse().join('/');
    if (value && type === 'time') { const [h, m] = value.split(':'); texto = `${String(h % 12 || 12).padStart(2, '0')}:${m} ${h < 12 ? 'a. m.' : 'p. m.'}`; }
    i._original = { type, value, estilo };
    // El estilo de la app depende del tipo de campo: se copia para que no cambie al ser texto.
    const c = getComputedStyle(i);
    const copia = Object.fromEntries(['border', 'borderRadius', 'padding', 'height', 'font', 'color', 'backgroundColor'].map((k) => [k, c[k]]));
    i.type = 'text';
    i.value = texto;
    Object.assign(i.style, copia);
    if (ancho) i.style.width = ancho + 'px';
    if (type === 'date') i.style.background = `${icono} no-repeat right 12px center ${getComputedStyle(i).backgroundColor}`;
  });
}"""
FECHAS_COMO_ESTABAN = """() => document.querySelectorAll('input').forEach((i) => {
  if (!i._original) return;
  const { type, value, estilo } = i._original;
  i.type = type;
  i.value = value;
  estilo === null ? i.removeAttribute('style') : i.setAttribute('style', estilo);
  delete i._original;
})"""


# ───────── Base y app aparte ─────────


def correr(*orden, entrada=None):
    resultado = subprocess.run(orden, cwd=RAIZ, input=entrada, capture_output=True, text=True)
    if resultado.returncode:
        sys.exit(f"Falló: {' '.join(orden[:6])}…\n{resultado.stdout[-1500:]}\n{resultado.stderr[-1500:]}")
    return resultado.stdout


def en_db(orden):
    correr("docker", "compose", "exec", "-T", "db", "sh", "-c", orden)


def borrar_base(nombre):
    if not nombre.startswith("elbuensabor_ayuda"):
        sys.exit("Solo se borran las bases de las capturas.")
    en_db(f'dropdb -U "$POSTGRES_USER" --if-exists --force {nombre}')


def base(puesto):
    return f"elbuensabor_ayuda_{puesto}"


def contenedor(puesto):
    return f"elbuensabor-ayuda-web-{puesto}"


def url(puesto):
    return f"http://localhost:{8010 + puesto}"


def restaurar(puesto):
    borrar_base(base(puesto))
    en_db(f'createdb -U "$POSTGRES_USER" -T {PLANTILLA} {base(puesto)}')


def en_app(orden, entrada=None):
    return correr("docker", "compose", "run", "--rm", "--no-deps", "-T", "-e", f"POSTGRES_DB={PLANTILLA}", "web", "sh", "-c", orden, entrada=entrada)


def preparar():
    limpiar()
    en_db(f'createdb -U "$POSTGRES_USER" {PLANTILLA}')
    en_app("python manage.py migrate -v0 && python manage.py seed_demo")
    salida = en_app("python manage.py shell", entrada=f"exec({(Path(__file__).parent / 'datos.py').read_text()!r}, globals())\n")
    sesiones = next((l.split("SESIONES=", 1)[1] for l in salida.splitlines() if "SESIONES=" in l), None)
    if sesiones is None:
        sys.exit(f"No se pudieron cargar los datos:\n{salida[-1500:]}")
    return json.loads(sesiones)


def levantar(puesto):
    restaurar(puesto)
    correr("docker", "compose", "run", "-d", "--rm", "--no-deps", "--name", contenedor(puesto),
           "-p", f"127.0.0.1:{8010 + puesto}:8000", "-e", f"POSTGRES_DB={base(puesto)}",
           "web", "python", "manage.py", "runserver", "--noreload", "0.0.0.0:8000")
    for _ in range(60):
        try:
            urllib.request.urlopen(url(puesto) + "/cuenta/ingresar/", timeout=2)
            return
        except urllib.error.HTTPError:
            return  # ya responde
        except OSError:
            time.sleep(0.5)
    sys.exit("La app de las capturas no arrancó.")


def limpiar():
    subprocess.run(["docker", "rm", "-f", *map(contenedor, range(PUESTOS))], capture_output=True)
    for nombre in [*map(base, range(PUESTOS)), PLANTILLA]:
        borrar_base(nombre)


# ───────── Fotos ─────────


class Pantalla:
    """Una página del navegador con un rol y un tamaño, y cómo fotografiarla."""

    def __init__(self, navegador, direccion, medidas, sesion=None, celular=False, ancho=ANCHO):
        self.direccion, self.celular, self.medidas = direccion, celular, medidas
        ancho, alto = (390, 844) if celular else (ancho, 1100)
        self.ancho = ancho
        self.contexto = navegador.new_context(
            viewport={"width": ancho, "height": alto}, device_scale_factor=2 if celular else ESCALA,
            locale="es-CO", timezone_id="America/Bogota", has_touch=celular, is_mobile=celular, reduced_motion="reduce",
        )
        if sesion:
            self.contexto.add_cookies([{"name": "sessionid", "value": sesion, "url": direccion}])
        self.p = self.contexto.new_page()
        self.p.set_default_timeout(8000)
        self.cuadros = None

    def ir(self, ruta):
        self.p.goto(self.direccion + ruta, wait_until="networkidle")
        self.p.evaluate("document.fonts.ready")
        return self

    def lista(self):
        """Espera a que HTMX y Alpine terminen, y quita los avisos para que no tapen nada."""
        self.p.wait_for_timeout(150)
        self.p.wait_for_function("!document.querySelector('.htmx-request, .htmx-swapping, .htmx-settling')")
        self.p.wait_for_load_state("networkidle")

    def v(self, selector):
        return self.p.locator(selector).locator("visible=true").first

    def clic(self, selector):
        self.v(selector).click()
        self.lista()

    def elegir(self, etiqueta, texto, dentro=""):
        """Escribe en un buscador y elige el primer resultado."""
        campo = self.v(f'{dentro} input[role=combobox][aria-label="{etiqueta}"]')
        campo.click()
        campo.fill(texto)
        self.p.wait_for_timeout(450)
        self.v(".combobox__opcion").click()
        self.lista()

    def sin_avisos(self):
        self.p.evaluate("document.querySelectorAll('.tira').forEach((t) => t.remove())")

    def _recorte(self, selectores, margen):
        vista = self.p.viewport_size
        cajas = [self.v(s).bounding_box() for s in selectores]
        x0 = max(0, min(c["x"] for c in cajas) - margen)
        y0 = max(0, min(c["y"] for c in cajas) - margen)
        x1 = min(vista["width"], max(c["x"] + c["width"] for c in cajas) + margen)
        y1 = min(vista["height"], max(c["y"] + c["height"] for c in cajas) + margen)
        return {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}

    def _disparar(self, **opciones):
        self.p.evaluate(FECHAS_EN_ESPANOL)
        try:
            return Image.open(io.BytesIO(self.p.screenshot(**opciones))).convert("RGB")
        finally:
            self.p.evaluate(FECHAS_COMO_ESTABAN)

    def foto(self, nombre, *selectores, marca=None, margen=16, alto_max=None):
        """Recorta lo que abarcan los selectores. `marca` pone el recuadro dorado sobre lo que hay que tocar."""
        self.sin_avisos()
        self.p.evaluate("document.activeElement?.blur()")
        self.p.mouse.move(0, 0)
        self.v(selectores[0]).evaluate("(e) => { const c = e.getBoundingClientRect(); if (c.top < 90 || c.bottom > innerHeight) window.scrollBy(0, c.top - 110); }")
        if marca:
            self.p.evaluate(MARCA, self.v(marca).bounding_box())
        recorte = self._recorte(selectores, margen)
        if alto_max:
            recorte["height"] = min(recorte["height"], alto_max)
        imagen = self._disparar(clip=recorte, animations="disabled")
        self.p.evaluate(MARCA, None)
        self._guardar(nombre + ("-celular" if self.celular else ""), imagen)

    def _guardar(self, nombre, imagen, **opciones):
        destino = SALIDA / f"{nombre}.webp"
        destino.parent.mkdir(parents=True, exist_ok=True)
        imagen.save(destino, "WEBP", **{"quality": 82, "method": 6, **opciones})
        factor = 1 if "save_all" in opciones else (2 if self.celular else ESCALA)
        self.medidas[nombre] = [round(imagen.width / factor), round(imagen.height / factor)]
        print(f"  {nombre} · {destino.stat().st_size // 1024} KB")

    # Animaciones: una lista de (imagen, milisegundos) con un cursor dibujado.

    def grabar(self):
        self.p.set_viewport_size({"width": self.ancho, "height": 900})  # el popup cabe entero en el cuadro
        self.cuadros, self.cursor = [], (800, 620)
        self.cuadro(700)

    def cuadro(self, ms, clic=False):
        self.p.evaluate(CURSOR, [*self.cursor, clic])
        lateral = {"x": 264, "y": 64, "width": self.ancho - 264, "height": 836}
        imagen = self._disparar(clip=lateral, scale="css")
        imagen = imagen.resize((ANCHO_ANIMACION, round(imagen.height * ANCHO_ANIMACION / imagen.width)), Image.LANCZOS)
        self.cuadros.append((imagen, ms))

    def mover(self, selector):
        self.v(selector).scroll_into_view_if_needed()
        caja = self.v(selector).bounding_box()
        destino = (caja["x"] + min(caja["width"] / 2, 160), caja["y"] + caja["height"] / 2)
        inicio = self.cursor
        for i in range(1, 6):
            t = i / 5
            t = t * t * (3 - 2 * t)
            self.cursor = tuple(a + (b - a) * t for a, b in zip(inicio, destino))
            self.cuadro(60)

    def tocar(self, selector, ms=900):
        self.mover(selector)
        self.cuadro(350, clic=True)
        self.clic(selector)
        self.cuadro(ms)

    def teclear(self, selector, texto, ms=500):
        self.mover(selector)
        self.v(selector).click()
        self.v(selector).fill("")
        for i in range(2, len(texto) + 2, 2):
            self.v(selector).fill(texto[:i])
            self.cuadro(140)
        self.p.wait_for_timeout(450)
        self.cuadro(ms)

    def buscar(self, etiqueta, texto):
        self.teclear(f'input[role=combobox][aria-label="{etiqueta}"]', texto)
        self.tocar(".combobox__opcion", 500)

    def terminar(self, nombre):
        self.cuadro(2500)
        imagenes, tiempos = zip(*self.cuadros)
        self._guardar(f"{nombre}-animacion", imagenes[0], save_all=True, append_images=list(imagenes[1:]),
                      duration=list(tiempos), loop=0, quality=70, method=4)
        self.cuadros = None
        self.p.evaluate("document.getElementById('cursor-ayuda').remove()")
        self.p.set_viewport_size({"width": self.ancho, "height": 1100})

    def cerrar(self):
        self.contexto.close()


MODAL = ".modal__caja"


# ───────── Una función por guía ─────────


def primeros_pasos(abrir):
    p = abrir(None).ir("/cuenta/ingresar/")
    p.foto("primeros-pasos/ingresar", "h1", "form", ".cuenta__enlace", margen=20)
    # Con el rol Info: su menú es el más corto y no enseña módulos que otros roles no ven.
    p = abrir("info").ir("/calendario/")
    p.foto("primeros-pasos/menu", ".lateral__marca", ".nav", margen=12)
    p.clic(".usuario__boton")
    p.foto("primeros-pasos/usuario", ".usuario__boton", ".usuario__menu", marca=".usuario__opcion")
    c = abrir("info", celular=True).ir("/calendario/")
    c.clic(".usuario__boton")
    c.foto("primeros-pasos/usuario", ".usuario__boton", ".usuario__menu", marca=".usuario__opcion")
    c.p.keyboard.press("Escape")
    c.clic(".barra__menu")
    c.p.wait_for_timeout(300)
    c.foto("primeros-pasos/menu", ".lateral", margen=0, alto_max=420)
    p.ir("/calendario/").clic("#boton-programar")
    campo = p.v('.modal input[aria-label="Cliente"]')
    campo.click()
    campo.fill("mar")
    p.p.wait_for_timeout(450)
    p.p.evaluate("document.activeElement.blur = () => {}")
    p.foto("primeros-pasos/buscador", '.modal .campo:has(input[aria-label="Cliente"]) .combobox__campo', ".combobox__panel")


def resumen(abrir):
    p = abrir("sa").ir("/resumen/?periodo=mes")
    p.foto("resumen/tarjetas", ".resumen__kpis")
    p.foto("resumen/periodo", ".encabezado__acciones")
    p.foto("resumen/numeros", ".resumen__numeros")
    p.foto("resumen/atender", ".resumen__atender", alto_max=560)


def reportes(abrir):
    p = abrir("gestion").ir("/reportes/?reporte=ventas-dia&atajo=mes")
    p.foto("reportes/elegir", ".reportes", alto_max=640)
    p.foto("reportes/descargar", ".encabezado__acciones")
    p = abrir("sa").ir("/reportes/?reporte=resultados&atajo=mes")
    p.foto("reportes/finanzas", ".reportes", alto_max=760)


def despachos(abrir):
    p = abrir("gestion").ir("/despachos/")
    campo = p.v('input[aria-label="Empleado"]')
    campo.click()
    campo.fill("car")
    p.p.wait_for_timeout(450)
    p.p.evaluate("document.activeElement.blur = () => {}")
    p.foto("despachos/empleado", ".despachos__empleado", ".combobox__panel")
    p.p.reload()
    p.elegir("Empleado", "memín")
    p.elegir("Producto", "arepa")
    p.v(".agregar__cantidad .stepper__valor").fill("20")
    p.p.wait_for_timeout(200)
    p.foto("despachos/agregar", ".agregar", marca=".agregar__boton")
    p.foto("despachos/lista", ".entregado", marca=".entregado tbody .acciones")
    p.foto("despachos/despachar", ".barra-accion", marca=".barra-accion__boton")
    p.ir("/despachos/")
    p.elegir("Empleado", "juan")
    p.foto("despachos/salido", ".despacho-salido", marca=".despacho-salido .boton--primario")
    p.clic(".despacho-salido .boton--primario")
    p.foto("despachos/editar", MODAL)
    p.ir("/despachos/")
    p.grabar()
    p.buscar("Empleado", "memín")
    p.buscar("Producto", "arepa")
    p.teclear(".agregar__cantidad .stepper__valor", "20")
    p.tocar(".agregar__boton", 1200)
    p.tocar(".barra-accion__boton", 1500)
    p.terminar("despachos/despachar")


def llenar_credito(p):
    p.elegir("Cliente", "marta", ".modal")
    p.v(".credito-productos .stepper__valor").fill("5")
    p.p.wait_for_timeout(200)


def en_reparto(abrir):
    boton = '.reparto .boton:has-text("Agregar crédito")'
    for rol, sufijo in (("gestion", ""), ("info", "-info")):
        p = abrir(rol, ancho=1440).ir("/en-reparto/")
        p.foto(f"en-reparto/tarjetas{sufijo}", ".kpis--reparto", ".repartos", alto_max=760)
        p.foto(f"en-reparto/agregar-credito{sufijo}", ".reparto", marca=boton)
        p.clic(boton)
        llenar_credito(p)
        p.foto(f"en-reparto/credito{sufijo}", MODAL)
        c = abrir(rol, celular=True).ir("/en-reparto/")
        c.foto(f"en-reparto/tarjetas{sufijo}", ".kpis--reparto", ".reparto", alto_max=700)
        c.foto(f"en-reparto/agregar-credito{sufijo}", ".reparto", marca=boton, alto_max=700)
    p = abrir("gestion").ir("/en-reparto/")
    p.grabar()
    p.tocar(boton)
    p.buscar("Cliente", "marta")
    p.teclear(".credito-productos .stepper__valor", "5")
    p.tocar('.modal__pie button[type="submit"]', 1500)
    p.terminar("en-reparto/agregar-credito")
    p.foto("en-reparto/cobrar", ".reparto__creditos", marca='.boton:has-text("Marcar cobrado")')


def calendario(abrir):
    manana = str(date.today() + timedelta(days=1))
    for rol, sufijo in (("gestion", ""), ("info", "-info")):
        p = abrir(rol).ir("/calendario/")
        p.foto(f"calendario/mes{sufijo}", ".mes")
        p.foto(f"calendario/lista{sufijo}", ".lista-pedidos", alto_max=620)
        p.foto(f"calendario/programar{sufijo}", ".encabezado", marca="#boton-programar")
        c = abrir(rol, celular=True).ir("/calendario/")
        c.foto(f"calendario/mes{sufijo}", ".mes", margen=8)
        for q in (p, c):
            q.clic("#boton-programar" if q is p else ".fab")
            q.elegir("Producto", "arepa", ".modal")
            q.v(".modal .stepper__valor").fill("20")
            q.v('.modal input[type="date"]').fill(manana)
            q.v('.modal input[type="time"]').fill("07:30")
            q.elegir("Cliente", "marta", ".modal")
            q.elegir("Repartidor", "memín", ".modal")
            q.p.evaluate("document.querySelector('.modal__cuerpo').scrollTop = 0")
            q.foto(f"calendario/formulario{sufijo}", MODAL, margen=0 if q is c else 16)
        p.ir("/calendario/")
        p.grabar()
        p.tocar("#boton-programar")
        p.buscar("Producto", "arepa")
        p.teclear(".modal .stepper__valor", "20")
        p.v('.modal input[type="date"]').fill(manana)
        p.v('.modal input[type="time"]').fill("07:30")
        p.buscar("Cliente", "marta")
        p.buscar("Repartidor", "memín")
        p.tocar('.modal__pie button[type="submit"]', 1500)
        p.terminar(f"calendario/programar{sufijo}")
    p = abrir("gestion").ir("/calendario/")
    p.foto("calendario/asignar", ".pedidos .pedido", marca=".pedido__acciones .boton--primario", margen=12)
    p.clic(".pedido__acciones .boton-icono--eliminar")
    p.foto("calendario/cancelar", "#confirmacion[open] > *")


def entregas(abrir):
    p = abrir("gestion", ancho=1440).ir("/entregas/")
    p.foto("entregas/cuentas", ".por-recibir")
    p.foto("entregas/aviso-dias", ".alerta-dias", marca=".alerta-dias__boton")
    p.foto("entregas/por-cobrar", ".creditos-cobrar")
    p.clic(".alerta-dias__boton")
    p.foto("entregas/juntos", '.paso:has(#paso-dias)')
    c = abrir("gestion", celular=True).ir("/entregas/")
    c.foto("entregas/cuentas", ".por-recibir", margen=8)

    # La cuenta con devolución y crédito (ejemplo B del README).
    for q in (p, c):
        q.ir("/entregas/?pestana=todo")
        q.clic('.ficha-cuenta:has-text("Hace 2 días")') if q.p.locator('.ficha-cuenta:has-text("Hace 2 días")').count() else q.clic(".ficha-cuenta")
        q.foto("entregas/devoluciones", ".paso:has(#paso-devoluciones)", margen=8 if q is c else 16)
        q.foto("entregas/recibir", ".cuenta-dia__cierre", margen=8 if q is c else 16, marca=".cierre__total")
    p.foto("entregas/creditos", ".paso:has(#paso-creditos)", marca=".agregar-credito")
    p.clic(".cierre__parcial")
    p.v("#valor-parcial").fill("20000")
    p.p.wait_for_timeout(200)
    p.foto("entregas/parcial", MODAL, marca=".parcial-reparto")
    p.clic(".modal__pie .boton--borde")
    p.clic(".cobros-anteriores summary")
    p.v(".cobro-anterior input").check()
    p.p.wait_for_timeout(200)
    p.foto("entregas/anteriores", ".cobros-anteriores", ".cierre__total")
    p.v(".cobro-anterior input").uncheck()
    p.clic(".cobros-anteriores summary")
    p.grabar()
    p.mover(".cierre__total")
    p.cuadro(1200)
    p.tocar(".cierre__medio .segmentado__opcion")
    p.tocar(".cierre__boton", 1200)
    p.tocar("#confirmacion[open] [data-aceptar]", 1800)
    p.terminar("entregas/recibir")

    p.ir("/entregas/")
    p.clic('.ficha-cuenta:has-text("Parcial")')
    p.foto("entregas/parciales", ".paso:has(#paso-parciales)")
    p.ir("/entregas/")
    p.clic(".ficha-cuenta")
    p.clic(".cierre__boton")
    p.foto("entregas/confirmar", "#confirmacion[open] > *")
    p.ir("/entregas/?pestana=recibidas")
    p.elegir("Buscar vendedor", "memín")
    p.clic('.boton:has-text("Estado de cuenta")')
    p.foto("entregas/estado", MODAL, marca=".estado-cuenta__cifra--ganancia .boton")
    p = abrir("sa", ancho=1440).ir("/entregas/?pestana=recibidas")
    p.elegir("Buscar vendedor", "memín")
    p.clic('.boton:has-text("Estado de cuenta")')
    p.v(".estado-cuenta .tabla a").click()
    p.lista()
    p.clic('.boton:has-text("Reabrir entrega")')
    p.v("#comentario-reabrir").fill("Faltó registrar una devolución de 5 paquetes")
    p.foto("entregas/reabrir", MODAL)


def ventas(abrir):
    p = abrir("gestion").ir("/ventas/")
    boton = '.encabezado__acciones .boton--accion'
    p.foto("ventas/nueva", ".encabezado", ".kpis", marca=boton)
    p.clic(boton)
    p.elegir("Vendedor", "memín", ".modal")
    p.elegir("Producto", "arepa", ".modal")
    p.v(".modal .stepper__valor").fill("8")
    p.p.wait_for_timeout(200)
    p.foto("ventas/formulario", MODAL)
    p.ir("/ventas/")
    p.clic('.tabla--ventas .boton:has-text("Ver")')
    p.clic('.enlace-boton--peligro')
    p.v('.modal input[name="motivo"]').fill("Se registró dos veces")
    p.foto("ventas/anular", MODAL)
    p.ir("/ventas/")
    p.grabar()
    p.tocar(boton)
    p.buscar("Vendedor", "memín")
    p.buscar("Producto", "arepa")
    p.teclear(".modal .stepper__valor", "8")
    p.tocar('.modal__pie button[type="submit"]', 1500)
    p.terminar("ventas/nueva")


def catalogo(p, ruta, carpeta, llenar):
    """Lo común de las listas: el botón de crear y el popup lleno."""
    p.ir(ruta)
    p.foto(f"{carpeta}/lista", ".encabezado", ".kpis", ".lista", marca=".boton--nuevo", alto_max=560)
    p.clic(".boton--nuevo")
    llenar(p)
    p.p.evaluate("document.querySelector('.modal__cuerpo').scrollTop = 0")
    p.foto(f"{carpeta}/formulario", MODAL)


def escribir(p, **campos):
    for nombre, valor in campos.items():
        p.v(f'.modal [name="{nombre}"]').fill(valor)


def opcion(p, texto):
    p.v(f'.modal label:has(input[type=radio]):has-text("{texto}")').click()


def productos(abrir):
    def llenar(p):
        escribir(p, nombre="PAQUETE AREPA 500 X10 UND")
        opcion(p, "Arepas")
        escribir(p, costo_unitario="2800")

    catalogo(abrir("gestion"), "/productos/", "productos", llenar)


def empleados(abrir):
    def llenar(p):
        opcion(p, "Repartidor")
        escribir(p, primer_nombre="Andrés", primer_apellido="Lozano", apodo="Tato", celular="300 000 0009", porcentaje_ganancia="20")

    catalogo(abrir("gestion"), "/empleados/", "empleados", llenar)


def clientes(abrir):
    def llenar(p):
        escribir(p, primer_nombre="Gloria", primer_apellido="Prada", telefono="310 000 0009", nombre_negocio="Panadería La Espiga")

    p = abrir("gestion")
    catalogo(p, "/clientes/", "clientes", llenar)
    p.p.locator('.modal [name="via_tipo"]').select_option("CALLE")
    escribir(p, via_numero="10", via_cruce="5", via_placa="20", barrio="Centro")
    p.p.wait_for_timeout(200)
    p.v(".direccion-cliente").evaluate("(e) => e.scrollIntoView({ block: 'start' })")
    p.foto("clientes/direccion", ".direccion-cliente")


def compras(abrir):
    def llenar(p):
        p.elegir("Proveedor", "molinos", ".modal")
        escribir(p, detalle="Maíz amarillo · 8 bultos", valor="320000")

    facturas(abrir("sa"), "/compras/", "compras", llenar)


def gastos(abrir):
    def llenar(p):
        opcion(p, "Transporte")
        escribir(p, detalle="Domicilio de insumos", valor="25000")

    facturas(abrir("sa"), "/gastos/", "gastos", llenar)


def facturas(p, ruta, carpeta, llenar):
    catalogo(p, ruta, carpeta, llenar)
    p.v(".factura-pago .interruptor").click()
    p.p.wait_for_timeout(200)
    p.foto(f"{carpeta}/por-pagar", ".factura-pago", marca=".factura-pago .interruptor")
    p.ir(ruta + "?estado=por_pagar")
    p.foto(f"{carpeta}/pagar", ".lista .tabla-contenedor", marca=".boton-pagar")


def nomina(abrir):
    def llenar(p):
        p.elegir("Empleado", "luis", ".modal")
        opcion(p, "Salario")
        escribir(p, valor="160000")

    p = abrir("sa")
    catalogo(p, "/nomina/", "nomina", llenar)
    p.ir("/nomina/")
    p.clic(".boton--nuevo")
    p.elegir("Empleado", "rosa", ".modal")
    opcion(p, "Salario")
    escribir(p, valor="180000", abono_capital="100000")
    p.p.wait_for_timeout(200)
    p.v(".abono-nomina").evaluate("(e) => e.scrollIntoView({ block: 'center' })")
    p.foto("nomina/prestamo", ".abono-nomina")
    p.ir("/nomina/")
    p.grabar()
    p.tocar(".boton--nuevo")
    p.buscar("Empleado", "luis")
    p.tocar('.modal label:has(input[type=radio]):has-text("Salario")', 500)
    p.teclear('.modal [name="valor"]', "160000")
    p.tocar('.modal__pie button[type="submit"]', 1500)
    p.terminar("nomina/lista")


def proveedores(abrir):
    catalogo(abrir("sa"), "/proveedores/", "proveedores",
             lambda p: escribir(p, nombre="Granos La Cosecha", telefono="310 000 0109", nota="Maíz y sal"))


def movimientos_caja(abrir):
    p = abrir("sa")

    def llenar(p):
        opcion(p, "Aporte del dueño")
        escribir(p, valor="500000")

    catalogo(p, "/movimientos-caja/", "movimientos-caja", llenar)
    opcion(p, "Préstamo recibido")
    escribir(p, valor="1200000", persona="Cooperativa de ejemplo", meses="6", interes_mensual="7")
    p.p.wait_for_timeout(200)
    p.foto("movimientos-caja/prestamo", MODAL)

    def abrir_detalle(tipo):
        p.ir(f"/movimientos-caja/?tipo={tipo}" + ("" if tipo == "AHORRO" else "&estado=ABIERTO"))
        p.v(".tabla tbody a.enlace").click()
        p.lista()

    abrir_detalle("AHORRO")
    p.foto("movimientos-caja/ahorro", ".encabezado", ".catalogo__principal", alto_max=620)
    abrir_detalle("PRESTAMO_RECIBIDO")
    p.foto("movimientos-caja/cuotas", ".encabezado", ".tarjeta:has(#titulo-cuotas)", marca=".encabezado__acciones .boton--accion")
    abrir_detalle("INVERSION")
    p.foto("movimientos-caja/inversion", ".encabezado", ".kpis", marca=".encabezado__acciones .boton--accion")
    p.clic('.acciones-detalle .boton:has-text("Cerrar")')
    escribir(p, motivo="El fondo cerró y no devolvió el resto")
    p.foto("movimientos-caja/cerrar", MODAL)


def usuarios(abrir):
    p = abrir("sa").ir("/usuarios/")
    p.foto("usuarios/roles", ".roles")
    p.foto("usuarios/acciones", ".tabla tbody tr:nth-child(2)", marca='.tabla tbody tr:nth-child(2) [title="Generar enlace de contraseña"]', margen=10)

    def llenar(p):
        escribir(p, nombre="Camila Ortiz", documento="10000009")
        p.p.locator('.modal [name="rol"]').select_option("GESTION")

    catalogo(p, "/usuarios/", "usuarios", llenar)
    p.clic('.modal__pie button[type="submit"]')
    p.p.evaluate("document.querySelector('.enlace-nuevo__url').value = 'https://elbuensabor.ejemplo.com/cuenta/crear/…'")
    p.foto("usuarios/enlace", ".enlace-nuevo", marca=".enlace-nuevo .boton")


GUIAS = {f.__name__: f for f in (
    primeros_pasos, resumen, reportes, despachos, en_reparto, calendario, entregas, ventas, productos, empleados,
    clientes, compras, nomina, gastos, proveedores, movimientos_caja, usuarios,
)}


def trabajar(puesto, nombres, sesiones):
    """Toma las guías de un puesto. Devuelve las medidas de las imágenes y lo que falló."""
    medidas, fallas = {}, []
    levantar(puesto)
    with sync_playwright() as pw:
        navegador = pw.chromium.launch()
        for i, nombre in enumerate(nombres):
            if i:
                restaurar(puesto)
            abiertas = []

            def abrir(rol, **opciones):
                abiertas.append(Pantalla(navegador, url(puesto), medidas, sesiones.get(rol), **opciones))
                return abiertas[-1]

            try:
                GUIAS[nombre](abrir)
            except Exception as error:  # se sigue con las demás y al final se dice cuáles fallaron
                fallas.append(f"{nombre}: {str(error)[:900]}")
            for pantalla in abiertas:
                pantalla.cerrar()
        navegador.close()
    return medidas, fallas


def main(pedidas):
    desconocidas = set(pedidas) - set(GUIAS)
    if desconocidas:
        sys.exit(f"No existe: {', '.join(desconocidas)}. Opciones: {', '.join(GUIAS)}")
    # Las que tienen animación tardan más: van de primeras para repartir la carga.
    largas = ["calendario", "entregas", "en_reparto", "despachos", "ventas", "nomina"]
    nombres = sorted(pedidas or GUIAS, key=lambda n: largas.index(n) if n in largas else len(largas))
    turnos = [nombres[i::PUESTOS] for i in range(PUESTOS) if nombres[i::PUESTOS]]
    medidas = json.loads(MEDIDAS.read_text()) if MEDIDAS.exists() else {}
    fallas = []
    try:
        sesiones = preparar()
        with ProcessPoolExecutor(len(turnos)) as grupo:
            tareas = [grupo.submit(trabajar, i, turno, sesiones) for i, turno in enumerate(turnos)]
            for tarea in tareas:
                nuevas, malas = tarea.result()
                medidas.update(nuevas)
                fallas += malas
    finally:
        limpiar()
        MEDIDAS.write_text(json.dumps(dict(sorted(medidas.items())), indent=1) + "\n")
    if fallas:
        sys.exit("\nFallaron:\n" + "\n".join(fallas))


if __name__ == "__main__":
    main(sys.argv[1:])
