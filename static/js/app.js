/* Ayudas para las vistas previas en pantalla. Los montos que valen los calcula el servidor. */

// "2,5" o "2.5" -> 2.5
window.numero = (valor) => {
  const n = parseFloat(String(valor ?? "").replace(",", "."));
  return Number.isFinite(n) ? n : 0;
};

// Suma o resta en el stepper sin bajar de 1 (las fracciones se escriben a mano: 2,5 kg).
window.pasoCantidad = (valor, paso) => {
  const n = Math.round((window.numero(valor) + paso) * 100) / 100;
  return String(Math.max(1, n)).replace(".", ",");
};

// 127000 -> "$127.000"
window.pesos = (valor) => "$" + Math.round(valor || 0).toLocaleString("es-CO").replace(/,/g, ".");

// Popup «Editar despacho»: filas de productos con vista previa de totales.
document.addEventListener("alpine:init", () => {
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
