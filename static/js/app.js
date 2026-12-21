/* Ayudas para las vistas previas en pantalla. Los montos que valen los calcula el servidor. */

// "2,5" o "2.5" -> 2.5
window.numero = (valor) => {
  const n = parseFloat(String(valor ?? "").replace(",", "."));
  return Number.isFinite(n) ? n : 0;
};

// Suma o resta en el stepper sin bajar del mínimo (1, o 0 en devoluciones) ni pasar del máximo.
// Las fracciones se escriben a mano: 2,5 kg.
window.pasoCantidad = (valor, paso, minimo = 1, maximo = Infinity) => {
  const n = Math.round((window.numero(valor) + paso) * 100) / 100;
  return String(Math.min(maximo, Math.max(minimo, n))).replace(".", ",");
};

// "$44.640" -> 44640 (solo dígitos)
window.aNumero = (valor) => Number(String(valor ?? "").replace(/\D/g, "")) || 0;

// 44640 -> "44.640"
window.miles = (valor) => Math.round(valor || 0).toLocaleString("es-CO").replace(/,/g, ".");

// 127000 -> "$127.000"
window.pesos = (valor) => (valor < 0 ? "-$" : "$") + window.miles(Math.abs(valor || 0));

// Menú: plegar o desplegar Operación, Gestión y Finanzas. Se recuerda en el navegador
// (base.html lo aplica antes de pintar; el grupo de la página actual siempre abre).
(() => {
  const raiz = document.documentElement;
  const plegados = () => new Set((raiz.dataset.menuPlegados || "").split(" ").filter(Boolean));
  const marcar = () => {
    const actuales = plegados();
    document.querySelectorAll("[data-plegar]").forEach((boton) => {
      boton.setAttribute("aria-expanded", String(!actuales.has(boton.dataset.plegar)));
    });
  };
  document.addEventListener("DOMContentLoaded", marcar);
  document.addEventListener("click", (evento) => {
    const boton = evento.target.closest("[data-plegar]");
    if (!boton) return;
    const actuales = plegados();
    const grupo = boton.dataset.plegar;
    actuales.has(grupo) ? actuales.delete(grupo) : actuales.add(grupo);
    raiz.dataset.menuPlegados = [...actuales].join(" ");
    try {
      // Lo guardado no incluye el grupo actual si se abrió solo; sí lo que el usuario plegó a mano.
      const guardados = new Set(JSON.parse(localStorage.getItem("menu-plegados") || "[]"));
      actuales.has(grupo) ? guardados.add(grupo) : guardados.delete(grupo);
      localStorage.setItem("menu-plegados", JSON.stringify([...guardados]));
    } catch (e) {}
    marcar();
  });
})();

// Entregas: vista previa del cierre de una o varias cuentas (fórmulas de 02-reglas-de-negocio.md).
document.addEventListener("alpine:init", () => {
  window.Alpine.data("cierreCuenta", (datos) => ({
    cuentas: datos.cuentas,
    modo: datos.modo,
    monto: datos.monto,
    medio: datos.medio,
    efectivo: datos.efectivo,
    transferencia: datos.transferencia,

    vendidoItem(item) {
      const n = Math.max(0, Math.round((numero(item.cantidad) - numero(item.devuelto)) * 100) / 100);
      return String(n).replace(".", ",");
    },
    valorItem(item) {
      return item.total - Math.round(numero(item.devuelto) * item.precio);
    },
    vendidoDe(cuenta) {
      return cuenta.items.reduce((suma, item) => suma + this.valorItem(item), 0);
    },
    comisionDe(cuenta) {
      return Math.round((this.vendidoDe(cuenta) * cuenta.porcentaje) / 100);
    },
    aRecibirDe(cuenta) {
      const pagadaHoy = this.modo === "PAGAR_HOY" ? this.comisionDe(cuenta) : 0;
      return this.vendidoDe(cuenta) - cuenta.creditos - pagadaHoy;
    },
    get devuelto() {
      return this.cuentas.reduce((s, c) => s + c.items.reduce((t, i) => t + Math.round(numero(i.devuelto) * i.precio), 0), 0);
    },
    get vendido() { return this.cuentas.reduce((s, c) => s + this.vendidoDe(c), 0); },
    get creditos() { return this.cuentas.reduce((s, c) => s + c.creditos, 0); },
    get comision() { return this.cuentas.reduce((s, c) => s + this.comisionDe(c), 0); },
    get aRecibir() { return this.cuentas.reduce((s, c) => s + this.aRecibirDe(c), 0); },
    get hayMonto() { return String(this.monto ?? "").trim() !== ""; },
    get diferencia() { return aNumero(this.monto) - this.aRecibir; },
    get mixtoDescuadrado() {
      const escrito = String(this.efectivo ?? "").trim() || String(this.transferencia ?? "").trim();
      return Boolean(escrito) && aNumero(this.efectivo) + aNumero(this.transferencia) !== aNumero(this.monto);
    },
  }));
});

// Popup «Editar despacho»: filas de productos con vista previa de totales.
document.addEventListener("alpine:init", () => {
  // Popup «Nueva venta»: filas de productos con el costo actual y la ganancia del vendedor (vista previa).
  window.Alpine.data("nuevaVenta", (filas, porcentaje) => ({
    filas: filas.map((f, i) => ({ ...f, clave: `f${i}` })),
    porcentaje: Number(porcentaje),
    _siguiente: filas.length,
    valorFila(fila) {
      return numero(fila.cantidad) * (fila.costo || 0);
    },
    get total() {
      return this.filas.reduce((suma, fila) => suma + Math.round(this.valorFila(fila)), 0);
    },
    agregarFila() {
      this.filas.push({ clave: `f${this._siguiente++}`, producto: "", texto: "", unidad: "", cantidad: "1", costo: null });
      this.$nextTick(() => this.$root.querySelector(".fila-edicion:last-child input[role=combobox]")?.focus());
    },
  }));

  window.Alpine.data("editarDespacho", (filas, porcentaje) => ({
    filas: filas.map((f, i) => ({ ...f, clave: `f${i}` })),
    porcentaje: Number(porcentaje),
    _siguiente: filas.length,

    // Si el producto no cambió conserva su precio; si cambió toma el costo actual.
    valorFila(fila) {
      const precio = fila.item && fila.producto === fila.productoOriginal ? fila.precio : fila.costo;
      return numero(fila.cantidad) * (precio || 0);
    },
    get total() {
      return this.filas.reduce((suma, fila) => suma + Math.round(this.valorFila(fila)), 0);
    },
    agregarFila() {
      this.filas.push({ clave: `f${this._siguiente++}`, item: null, producto: "", texto: "", unidad: "", cantidad: "1", costo: null });
      this.$nextTick(() => this.$root.querySelector(".fila-edicion:last-child input[role=combobox]")?.focus());
    },
  }));
});
