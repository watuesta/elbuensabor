/* Combobox con búsqueda y autocompletar (regla de interfaz del README: nunca un <select> largo).

   Uso (ver templates/componentes/combobox.html):
     x-data="combobox({ url: '/buscar/productos/', nombre: 'producto', modo: 'valor' })"

   modo "valor":  guarda el id elegido en un <input type="hidden" name="{nombre}">.
   modo "filtro": al elegir o al presionar Enter, envía el formulario que lo contiene (buscador de listas).
   Al elegir dispara el evento "combobox-elegido" con la opción ({id, texto, detalle, ...}).
   Al dejar de estar elegida (se escribe o se borra con la x) dispara "combobox-vaciado".
   La x borra lo escrito; si la lista está filtrada por este campo, además la vuelve a pedir sin el
   filtro (salvo con soloBorrar: ahí, si se sale del campo sin elegir otro, vuelve el que estaba).
*/
// Al programar un pedido: con el cliente nuevo sin crear, enviar el formulario borraría lo escrito.
// En captura, para detenerlo antes de que htmx lo mande.
document.addEventListener(
  "submit",
  (evento) => {
    const pendiente = evento.target.querySelector?.('[data-exige-crear][data-creando="si"]');
    if (!pendiente) return;
    evento.preventDefault();
    evento.stopImmediatePropagation();
    pendiente.dispatchEvent(new CustomEvent("falta-crear"));
  },
  true,
);

document.addEventListener("alpine:init", () => {
  // Quita tildes sin cambiar la longitud del texto, para resaltar "Gomez" dentro de "Gómez".
  const base = (texto) => Array.from(texto, (c) => c.normalize("NFD")[0].toLowerCase()).join("");

  window.Alpine.data("combobox", (config) => ({
    url: config.url,
    modo: config.modo || "valor",
    enviar: Boolean(config.enviar),
    soloBorrar: Boolean(config.soloBorrar),
    crearUrl: config.crearUrl || "",
    crearTipo: config.crearTipo || "cliente", // "cliente" o "proveedor"
    creando: false,
    nuevo: { primer_nombre: "", primer_apellido: "", telefono: "", nombre_negocio: "" },
    errorCrear: "",
    direccion: false, // «Agregar dirección» abierto (cliente nuevo al programar un pedido)
    texto: config.texto || "",
    valor: config.valor || "",
    apodo: config.apodo || "", // del empleado elegido; se ve mientras siga elegido
    opciones: [],
    abierto: false,
    activo: -1,
    cargando: false,
    _temporizador: null,
    _pedido: 0,
    // La página llegó filtrada por este campo: borrarlo con la x también quita el filtro.
    filtrando: !config.soloBorrar && Boolean(
      (config.modo === "filtro" && config.texto) || (config.enviar && config.valor),
    ),

    // La opción «+ Crear cliente «…»» va al final de la lista cuando se puede crear.
    get puedeCrear() {
      return Boolean(this.crearUrl) && this.texto.trim().length >= 2 && !this.creando;
    },
    get totalOpciones() {
      return this.opciones.length + (this.puedeCrear ? 1 : 0);
    },

    get idActivo() {
      return this.activo >= 0 ? `${this.$id("combobox")}-op-${this.activo}` : null;
    },

    escribir() {
      if (this.valor) this.$dispatch("combobox-vaciado");
      this.valor = "";
      clearTimeout(this._temporizador);
      this._temporizador = setTimeout(() => this.buscar(), 180);
    },

    limpiar() {
      const campo = this.$root.querySelector('input[role="combobox"]');
      this.cerrar();
      campo.value = "";
      // Como si se hubiera borrado a mano: corre escribir() y lo que la pantalla escuche con @input.
      campo.dispatchEvent(new Event("input", { bubbles: true }));
      clearTimeout(this._temporizador);
      this._pedido++; // una búsqueda en camino ya no vale
      this.cargando = false;
      this.opciones = [];
      if (this.filtrando) return this.$nextTick(() => this.$root.closest("form")?.requestSubmit());
      // Con el cursor ya puesto no hay evento «focus» que abra la lista.
      if (document.activeElement === campo) this.buscar();
      else campo.focus();
    },

    async buscar() {
      if (!this.url) return; // buscador de texto libre: Enter filtra la lista
      const pedido = ++this._pedido;
      this.cargando = true;
      try {
        const respuesta = await fetch(`${this.url}${this.url.includes("?") ? "&" : "?"}q=${encodeURIComponent(this.texto.trim())}`, {
          headers: { Accept: "application/json" },
        });
        const datos = await respuesta.json();
        if (pedido !== this._pedido) return; // llegó tarde: hay una búsqueda más nueva
        this.opciones = datos.resultados || [];
        // En modo filtro no se preselecciona nada: Enter filtra por lo escrito.
        this.activo = this.modo === "valor" && this.totalOpciones ? 0 : -1;
        this.abierto = true;
        // Popup que abre directo en este campo: se desplaza para que la lista no quede tapada por el pie.
        if (this.$root.closest(".modal") && this.$root.querySelector("[autofocus]")) {
          const panel = this.$root.querySelector(".combobox__panel");
          this.$nextTick(() => requestAnimationFrame(() => panel.scrollIntoView({ block: "nearest" }))); // ya pintado
        }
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
      this.creando = false;
      this.direccion = false;
    },

    // Salir del campo. Con soloBorrar la pantalla sigue siendo la del elegido: se repone su nombre
    // para que nunca quede sin decir de quién es.
    salir() {
      this.cerrar();
      if (!this.soloBorrar || this.valor || !config.valor) return;
      clearTimeout(this._temporizador);
      this._pedido++; // una búsqueda en camino ya no vale
      this.cargando = false;
      this.texto = config.texto;
      this.valor = config.valor;
      this.apodo = config.apodo || "";
    },

    mover(paso) {
      if (!this.abierto) return this.buscar();
      if (!this.totalOpciones) return;
      const n = this.totalOpciones;
      this.activo = this.activo < 0 ? (paso > 0 ? 0 : n - 1) : (this.activo + paso + n) % n;
      this.$nextTick(() => document.getElementById(this.idActivo)?.scrollIntoView({ block: "nearest" }));
    },

    enter(evento) {
      if (this.creando) {
        evento.preventDefault(); // con el cliente nuevo a medio llenar, no se reinicia ni se envía
        return;
      }
      if (this.abierto && this.activo >= 0) {
        evento.preventDefault();
        if (this.activo === this.opciones.length) this.abrirCrear();
        else this.elegir(this.opciones[this.activo]);
      } else {
        // Sin opción elegida, Enter envía el formulario: en modo filtro filtra la lista con lo
        // escrito; en Despachos agrega el producto ya elegido.
        this.cerrar();
      }
    },

    elegir(opcion) {
      this.texto = opcion.texto;
      this.valor = opcion.id;
      this.apodo = opcion.apodo || "";
      this.cerrar();
      this.$dispatch("combobox-elegido", opcion);
      if (this.modo === "filtro" || this.enviar) this.$nextTick(() => this.$root.closest("form")?.requestSubmit());
    },

    // Crear al vuelo. Cliente: nombre y apellido salen de lo escrito. Proveedor: el nombre completo.
    abrirCrear() {
      const [primero, ...resto] = this.texto.trim().split(/\s+/);
      this.nuevo = this.crearTipo === "proveedor"
        ? { nombre: this.texto.trim(), telefono: "" }
        : { primer_nombre: primero || "", primer_apellido: resto.join(" "), telefono: "", nombre_negocio: "" };
      this.errorCrear = "";
      this.direccion = false;
      this.creando = true;
      this.$nextTick(() => this.$root.querySelector(".combobox__crear input")?.focus());
    },

    // Enter crea; sobre un botón o un enlace hace lo suyo.
    enterAlCrear(evento) {
      if (evento.target.closest("button, a")) return;
      evento.preventDefault();
      evento.stopPropagation();
      this.crear();
    },

    // Los campos de la dirección (personas/_direccion_campos.html), si están abiertos.
    datosCrear() {
      const datos = new URLSearchParams(this.nuevo);
      this.$root.querySelectorAll(".combobox__direccion [name]").forEach((campo) => {
        if (campo.type !== "radio" || campo.checked) datos.append(campo.name, campo.value);
      });
      return datos;
    },

    // «Placa: Falta este dato de la dirección.», con el nombre que se ve en el formulario.
    erroresDireccion(errores) {
      return Object.entries(errores)
        .map(([nombre, mensajes]) => {
          const campo = this.$root.querySelector(`.combobox__direccion [name="${nombre}"]`);
          if (!campo) return "";
          const etiqueta = campo.closest(".campo")?.querySelector("label")?.textContent || "";
          return `${etiqueta.replace(/\*|\(opcional\)|^\s*[#-]/g, "").trim()}: ${mensajes.join(" ")}`;
        })
        .filter(Boolean);
    },

    async crear() {
      this.errorCrear = "";
      const token = document.querySelector("[name=csrfmiddlewaretoken]")?.value || "";
      const respuesta = await fetch(this.crearUrl, {
        method: "POST",
        headers: { "X-CSRFToken": token, Accept: "application/json" },
        body: this.datosCrear(),
      });
      const datos = await respuesta.json().catch(() => ({}));
      if (!respuesta.ok) {
        const errores = Object.values(datos.errores || {}).flat();
        const quien = this.crearTipo === "proveedor" ? "el proveedor" : "el cliente";
        let revisa = errores[0];
        if (this.crearTipo !== "proveedor") {
          const porCampo = datos.errores || {};
          const nombres = porCampo.primer_nombre || porCampo.primer_apellido ? ["Revisa nombre y apellido: son obligatorios."] : [];
          revisa = [...nombres, ...this.erroresDireccion(porCampo)].join(" ") || errores[0];
        }
        this.errorCrear = errores.length ? revisa : `No se pudo crear ${quien}. Intenta de nuevo.`;
        return;
      }
      this.creando = false;
      this.elegir(datos);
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
