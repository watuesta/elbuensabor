/* Combobox con búsqueda y autocompletar (regla del paquete de diseño: nunca un <select> largo).

   Uso (ver templates/componentes/combobox.html):
     x-data="combobox({ url: '/buscar/productos/', nombre: 'producto', modo: 'valor' })"

   modo "valor":  guarda el id elegido en un <input type="hidden" name="{nombre}">.
   modo "filtro": al elegir o al presionar Enter, envía el formulario que lo contiene (buscador de listas).
   Al elegir dispara el evento "combobox-elegido" con la opción ({id, texto, detalle, ...}).
*/
document.addEventListener("alpine:init", () => {
  // Quita tildes sin cambiar la longitud del texto, para resaltar "Gomez" dentro de "Gómez".
  const base = (texto) => Array.from(texto, (c) => c.normalize("NFD")[0].toLowerCase()).join("");

  window.Alpine.data("combobox", (config) => ({
    url: config.url,
    modo: config.modo || "valor",
    enviar: Boolean(config.enviar),
    texto: config.texto || "",
    valor: config.valor || "",
    opciones: [],
    abierto: false,
    activo: -1,
    cargando: false,
    _temporizador: null,
    _pedido: 0,

    get idActivo() {
      return this.activo >= 0 ? `${this.$id("combobox")}-op-${this.activo}` : null;
    },

    escribir() {
      this.valor = "";
      clearTimeout(this._temporizador);
      this._temporizador = setTimeout(() => this.buscar(), 180);
    },

    async buscar() {
      const pedido = ++this._pedido;
      this.cargando = true;
      try {
        const respuesta = await fetch(`${this.url}?q=${encodeURIComponent(this.texto.trim())}`, {
          headers: { Accept: "application/json" },
        });
        const datos = await respuesta.json();
        if (pedido !== this._pedido) return; // llegó tarde: hay una búsqueda más nueva
        this.opciones = datos.resultados || [];
        // En modo filtro no se preselecciona nada: Enter filtra por lo escrito.
        this.activo = this.modo === "valor" && this.opciones.length ? 0 : -1;
        this.abierto = true;
      } finally {
        if (pedido === this._pedido) this.cargando = false;
      }
    },

    abrir() {
      if (!this.abierto) this.buscar();
    },

    cerrar() {
      this.abierto = false;
      this.activo = -1;
    },

    mover(paso) {
      if (!this.abierto) return this.buscar();
      if (!this.opciones.length) return;
      const n = this.opciones.length;
      this.activo = this.activo < 0 ? (paso > 0 ? 0 : n - 1) : (this.activo + paso + n) % n;
      this.$nextTick(() => document.getElementById(this.idActivo)?.scrollIntoView({ block: "nearest" }));
    },

    enter(evento) {
      if (this.abierto && this.activo >= 0) {
        evento.preventDefault();
        this.elegir(this.opciones[this.activo]);
      } else {
        // Sin opción elegida, Enter envía el formulario: en modo filtro filtra la lista con lo
        // escrito; en Despachos agrega el producto ya elegido.
        this.cerrar();
      }
    },

    elegir(opcion) {
      this.texto = opcion.texto;
      this.valor = opcion.id;
      this.cerrar();
      this.$dispatch("combobox-elegido", opcion);
      if (this.modo === "filtro" || this.enviar) this.$nextTick(() => this.$root.closest("form")?.requestSubmit());
    },

    // Partes del texto para resaltar la coincidencia en negrita: [{t: "Juan ", m: false}, {t: "Car", m: true}, ...]
    partes(texto) {
      const buscado = base(this.texto.trim());
      const i = buscado ? base(texto).indexOf(buscado) : -1;
      if (i < 0) return [{ t: texto, m: false }];
      return [
        { t: texto.slice(0, i), m: false },
        { t: texto.slice(i, i + buscado.length), m: true },
        { t: texto.slice(i + buscado.length), m: false },
      ].filter((p) => p.t);
    },
  }));
});
