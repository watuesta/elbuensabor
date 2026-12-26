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

// Vistas en vivo (En reparto, Calendario): solo se refrescan si nadie está en medio de algo.
// Con un popup o la confirmación abiertos, escribiendo en un campo o con la pestaña oculta, se espera.
window.puedeRefrescar = () => {
  if (document.hidden) return false;
  if (document.querySelector("#modal .modal")) return false;
  if (document.getElementById("confirmacion")?.open) return false;
  const activo = document.activeElement;
  if (activo && activo.closest("input, textarea, select, [contenteditable]")) return false;
  return true;
};

// Justo antes de reemplazar una vista en vivo: si mientras llegaba la respuesta se abrió un popup o
// se empezó a escribir, se descarta (vuelve en 30 s). Si la sesión se cerró, la respuesta es el
// login sin #trabajo: se recarga la página completa en vez de dejar la vista vacía.
document.addEventListener("htmx:beforeSwap", (evento) => {
  const elemento = evento.detail.requestConfig?.elt || evento.detail.elt;
  if (!elemento?.hasAttribute?.("data-en-vivo")) return;
  const respuesta = evento.detail.serverResponse || "";
  if (!respuesta.includes('id="trabajo"')) {
    evento.detail.shouldSwap = false;
    window.location.reload();
    return;
  }
  if (!window.puedeRefrescar()) evento.detail.shouldSwap = false;
});

// Con la sesión vencida, htmx sigue la redirección y recibe el login: se recarga la página (que lleva
// a ingresar) en vez de pintar el login dentro de un popup.
document.addEventListener("htmx:beforeSwap", (evento) => {
  const login = document.body.dataset.loginUrl;
  const final = evento.detail.xhr?.responseURL;
  if (!login || !final || new URL(final).pathname !== login) return;
  evento.detail.shouldSwap = false;
  window.location.reload();
});

// htmx no pinta las respuestas con error (403, 500, sin conexión): se avisa para que nadie crea que
// la acción se guardó. Los refrescos en vivo no avisan: lo vuelven a intentar solos.
["htmx:responseError", "htmx:sendError"].forEach((tipo) =>
  document.addEventListener(tipo, (evento) => {
    const elemento = evento.detail.requestConfig?.elt || evento.detail.elt;
    if (elemento?.hasAttribute?.("data-en-vivo")) return;
    const zona = document.querySelector("#modal .modal__cuerpo") || document.getElementById("mensajes");
    if (!zona) return;
    zona.querySelector("[data-error-red]")?.remove();
    const aviso = document.createElement("p");
    aviso.className = "alerta alerta--error";
    aviso.dataset.errorRed = "";
    aviso.setAttribute("role", "alert");
    aviso.textContent =
      evento.detail.xhr?.status === 403
        ? "No se pudo completar: no tienes permiso o la página está desactualizada. Recárgala e intenta de nuevo."
        : "No se pudo completar la acción. Recarga la página para revisar cómo quedó e intenta de nuevo.";
    zona.prepend(aviso);
    aviso.scrollIntoView({ block: "center" });
  }),
);

// Entregas: no se recarga sola (se perdería lo que se está escribiendo). Cada 30 s pregunta si hubo
// cambios y, si los hay, muestra «Hay cambios nuevos · Actualizar».
(() => {
  const revisar = async () => {
    const inicial = document.querySelector("[data-version-url]");
    if (!inicial || document.hidden) return;
    try {
      const respuesta = await fetch(inicial.dataset.versionUrl, { headers: { Accept: "application/json" } });
      if (!respuesta.ok) return;
      const { version } = await respuesta.json();
      // «Última revisión hh:mm» del indicador En vivo.
      const revisado = document.querySelector("#en-vivo [data-revisado]");
      if (revisado) revisado.textContent = new Date().toLocaleTimeString("es-CO", { hour: "numeric", minute: "2-digit" });
      // Se vuelve a buscar: una acción propia pudo reemplazar la zona (y su versión) mientras tanto.
      const marca = document.querySelector("[data-version-url]");
      if (!marca) return;
      const aviso = document.getElementById(marca.dataset.aviso);
      if (aviso && version && version !== marca.dataset.version) aviso.hidden = false;
    } catch (e) {}
  };
  setInterval(revisar, 30000);
  document.addEventListener("visibilitychange", () => !document.hidden && revisar());
})();

// Confirmaciones con la marca en vez de confirm() del navegador (componentes/confirmacion.html).
// Un formulario con data-confirmar se detiene al enviarse; si la persona acepta, se envía de nuevo.
(() => {
  let pendiente = null; // { formulario, boton }

  document.addEventListener(
    "submit",
    (evento) => {
      const formulario = evento.target;
      if (!formulario.matches("form[data-confirmar]")) return;
      if (formulario.dataset.confirmado === "1") {
        delete formulario.dataset.confirmado; // ya aceptado: que siga (también con htmx)
        return;
      }
      const dialogo = document.getElementById("confirmacion");
      if (!dialogo || typeof dialogo.showModal !== "function") return; // sin <dialog>: se envía sin preguntar
      evento.preventDefault();
      evento.stopImmediatePropagation();
      pendiente = { formulario, boton: evento.submitter };
      dialogo.querySelector("#confirmacion-titulo").textContent = formulario.dataset.confirmarTitulo || "¿Seguro?";
      dialogo.querySelector("#confirmacion-texto").textContent = formulario.dataset.confirmar;
      dialogo.querySelector("[data-aceptar]").textContent = formulario.dataset.confirmarBoton || "Confirmar";
      dialogo.returnValue = "";
      dialogo.showModal();
      dialogo.querySelector("[data-volver]").focus(); // lo seguro primero
    },
    true,
  );

  document.addEventListener("DOMContentLoaded", () => {
    const dialogo = document.getElementById("confirmacion");
    if (!dialogo) return;
    // Clic en el fondo oscuro = Volver.
    dialogo.addEventListener("click", (evento) => {
      if (evento.target === dialogo) dialogo.close("no");
    });
    dialogo.addEventListener("close", () => {
      const datos = pendiente;
      pendiente = null;
      if (!datos || dialogo.returnValue !== "si") {
        datos?.boton?.focus();
        return;
      }
      datos.formulario.dataset.confirmado = "1";
      datos.formulario.requestSubmit(datos.boton || undefined);
    });
  });
})();

// Validación del navegador con mensajes de la app: en lugar del globo nativo («Completa este
// campo»), el campo se marca en rojo con el texto debajo, como los errores del servidor.
(() => {
  const mensaje = (campo) => {
    const v = campo.validity;
    if (v.valueMissing) return campo.type === "radio" || campo.type === "checkbox" ? "Elige una opción." : "Este campo es obligatorio.";
    if (v.typeMismatch) return campo.type === "email" ? "Escribe un correo válido, por ejemplo nombre@correo.com." : "Revisa el formato.";
    if (v.badInput) return "Escribe un valor válido.";
    if (v.rangeUnderflow) return `El valor mínimo es ${campo.min}.`;
    if (v.rangeOverflow) return `El valor máximo es ${campo.max}.`;
    if (v.tooLong) return `Máximo ${campo.maxLength} caracteres.`;
    if (v.tooShort) return `Mínimo ${campo.minLength} caracteres.`;
    if (v.stepMismatch) return "Revisa el valor: no tiene el formato esperado.";
    if (v.patternMismatch) return campo.title || "Revisa el formato.";
    return campo.validationMessage;
  };
  const contenedor = (campo) => campo.closest(".campo") || campo.parentElement;
  const limpiar = (campo) => {
    const caja = contenedor(campo);
    caja?.querySelectorAll(".campo__error[data-cliente]").forEach((p) => p.remove());
    if (caja && !caja.querySelector(".campo__error")) caja.classList.remove("campo--error");
    campo.removeAttribute("aria-invalid");
  };
  let primero = null;

  document.addEventListener(
    "invalid",
    (evento) => {
      const campo = evento.target;
      evento.preventDefault(); // sin globo del navegador
      limpiar(campo);
      const caja = contenedor(campo);
      if (caja) {
        const p = document.createElement("p");
        p.className = "campo__error";
        p.dataset.cliente = "";
        p.id = `${campo.id || campo.name}-error-cliente`;
        p.textContent = mensaje(campo);
        caja.classList.add("campo--error");
        caja.append(p);
        campo.setAttribute("aria-describedby", p.id);
      }
      campo.setAttribute("aria-invalid", "true");
      // Enfocar solo el primer campo con problema de cada intento de envío.
      if (!primero) {
        primero = campo;
        requestAnimationFrame(() => {
          primero?.focus();
          primero = null;
        });
      }
    },
    true,
  );
  // Al corregir, el aviso se va.
  ["input", "change"].forEach((tipo) =>
    document.addEventListener(tipo, (evento) => {
      const campo = evento.target;
      if (campo.hasAttribute?.("aria-invalid") && campo.validity?.valid) limpiar(campo); // validity no dispara «invalid»
    }),
  );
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
    // Créditos de días anteriores que el repartidor trae cobrados: solo su valor, sin comisión.
    anteriores: datos.anteriores || [],
    cobrar: (datos.cobrar || []).map(String),

    // Entrega reabierta: conserva lo escrito si la página se recarga (guardar una devolución, un crédito…).
    init() {
      if (!datos.recordar) return;
      const campos = ["modo", "monto", "medio", "efectivo", "transferencia", "cobrar"];
      try {
        const escrito = JSON.parse(sessionStorage.getItem(datos.recordar) || "{}");
        campos.forEach((campo) => { if (campo in escrito) this[campo] = escrito[campo]; });
        const vigentes = this.anteriores.map((c) => String(c.id));
        this.cobrar = this.cobrar.filter((id) => vigentes.includes(id));
      } catch (e) {}
      const guardar = () => {
        try {
          sessionStorage.setItem(datos.recordar, JSON.stringify(Object.fromEntries(campos.map((c) => [c, this[c]]))));
        } catch (e) {}
      };
      campos.forEach((campo) => this.$watch(campo, guardar));
    },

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
    cobradoDe(cuenta) {
      return this.vendidoDe(cuenta) - cuenta.creditos;
    },

    get devuelto() {
      return this.cuentas.reduce((s, c) => s + c.items.reduce((t, i) => t + Math.round(numero(i.devuelto) * i.precio), 0), 0);
    },
    get vendido() { return this.cuentas.reduce((s, c) => s + this.vendidoDe(c), 0); },
    get creditos() { return this.cuentas.reduce((s, c) => s + c.creditos, 0); },
    get comision() { return this.cuentas.reduce((s, c) => s + this.comisionDe(c), 0); },
    get cobrado() { return this.cuentas.reduce((s, c) => s + this.cobradoDe(c), 0); },
    // Con «Pagar hoy» se queda su ganancia de todo lo cobrado (varios días juntos: del total), hasta
    // donde alcance; el resto se acumula. El servidor reparte igual (entregas.repartir_ganancia_de_hoy).
    get pagadaHoy() { return this.modo === "PAGAR_HOY" ? Math.max(0, Math.min(this.comision, this.cobrado)) : 0; },
    get cobrosAnteriores() {
      return this.anteriores.filter((c) => this.cobrar.includes(String(c.id))).reduce((s, c) => s + c.valor, 0);
    },
    get nCobros() { return this.anteriores.filter((c) => this.cobrar.includes(String(c.id))).length; },
    get aRecibir() { return this.cobrado - this.pagadaHoy + this.cobrosAnteriores; },
    get acumulada() { return this.comision - this.pagadaHoy; },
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

// Popup «Agregar crédito» (En reparto): qué quedó debiendo de lo despachado.
// TODO = todo lo disponible · PRODUCTOS = cantidades elegidas · MONTO = un valor escrito.
document.addEventListener("alpine:init", () => {
  window.Alpine.data("creditoDespacho", (lineas, modo, cobrado) => ({
    lineas,
    modo,
    cobrado,
    disponible(linea) {
      return numero(linea.disponible);
    },
    cantidadDe(linea) {
      if (this.modo === "TODO") return this.disponible(linea);
      return Math.min(numero(linea.cantidad), this.disponible(linea));
    },
    valorDe(linea) {
      return Math.round(this.cantidadDe(linea) * linea.precio);
    },
    get total() {
      return this.lineas.reduce((suma, linea) => suma + this.valorDe(linea), 0);
    },
  }));
});

// Clientes: vista previa de la dirección por campos y enlace para probarla en el mapa.
// Repite las reglas de personas/direcciones.py y Cliente.direccion / url_mapa: cambiar las dos.
document.addEventListener("alpine:init", () => {
  const limpio = (valor) => String(valor ?? "").trim().replace(/\s+/g, " ");
  const parte = (valor) => limpio(valor).replace(/^[#\- ]+|[#\- ]+$/g, "");
  // "44 Sur" escrito en la casilla cuenta como "44" + Sur.
  const conSector = (valor, sector) => {
    const numero = parte(valor);
    const escrito = numero.match(/^(.*\d.*?)\s*(?<![a-z])(sur|este)\.?$/i);
    const base = escrito ? parte(escrito[1]) : numero;
    const lado = sector || (escrito ? escrito[2].toUpperCase() : "");
    return [base, lado && nombreVia(lado)].filter(Boolean).join(" ");
  };
  // "AVENIDA_CALLE" -> "Avenida Calle"
  const nombreVia = (tipo) => tipo.split("_").map((p) => p[0] + p.slice(1).toLowerCase()).join(" ");
  const busqueda = (texto) => "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(texto);
  const esEnlaceMaps = (valor) => {
    // Sobre el texto tal cual, como el servidor: `new URL` perdona «:443», «https:dominio» o «..».
    const crudo = valor.match(/^https:\/\/([^\/?#]*)([^?#]*)/i);
    if (!crudo || /[:@]/.test(crudo[1]) || /\.\.|%2e/i.test(crudo[2])) return false;
    let url;
    try { url = new URL(valor); } catch (e) { return false; }
    if (url.protocol !== "https:" || url.port || url.username || /[\s\\]/.test(valor)) return false;
    if (url.hostname === "maps.app.goo.gl") return url.pathname.length > 1;
    if (url.hostname === "goo.gl") return url.pathname.startsWith("/maps/");
    if (/^maps\.google\.com(\.co)?$/.test(url.hostname) && url.pathname === "/") return url.search.length > 1;
    return /^((www|maps)\.)?google\.com(\.co)?$/.test(url.hostname) && /^\/maps(\/|$)/.test(url.pathname);
  };

  window.Alpine.data("direccionCliente", (datos) => ({
    ...datos,
    get sinNomenclatura() { return this.formato_direccion === "SIN_NOMENCLATURA"; },
    get via() {
      const numero = conSector(this.via_numero, this.via_numero_sector);
      const cruce = conSector(this.via_cruce, this.via_cruce_sector);
      const placa = conSector(this.via_placa, this.via_placa_sector);
      if (!this.via_tipo && !numero && !cruce && !placa) return "";
      const tipo = this.via_tipo ? nombreVia(this.via_tipo) : "";
      return limpio(`${tipo} ${numero}${cruce || placa ? ` # ${cruce}-${placa}` : ""}`);
    },
    get texto() {
      const lugar = [this.complemento, this.barrio].map(limpio);
      if (this.sinNomenclatura) {
        if (!lugar.some(Boolean) && !limpio(this.indicaciones)) return "";
        return [...(lugar.some(Boolean) ? lugar : ["Sin nomenclatura"]), limpio(this.municipio)].filter(Boolean).join(", ");
      }
      if (!this.via && !lugar.some(Boolean)) return "";
      return [this.via, ...lugar, limpio(this.municipio)].filter(Boolean).join(", ");
    },
    // «44 Sur» escrito y «Este» en el selector: el servidor no lo guarda.
    get sectorContradictorio() {
      if (this.sinNomenclatura) return false;
      return ["via_numero", "via_cruce", "via_placa"].some((campo) => {
        const escrito = parte(this[campo]).match(/^.*\d.*?\s*(?<![a-z])(sur|este)\.?$/i);
        const lado = this[`${campo}_sector`];
        return Boolean(escrito && lado && escrito[1].toUpperCase() !== lado);
      });
    },
    get completa() {
      if (!limpio(this.municipio)) return false;
      if (this.sinNomenclatura) return Boolean(limpio(this.barrio) || limpio(this.indicaciones));
      return Boolean(this.via_tipo && parte(this.via_numero) && parte(this.via_cruce) && parte(this.via_placa));
    },
    get enlaceErrado() { return Boolean(limpio(this.enlace_maps)) && !esEnlaceMaps(limpio(this.enlace_maps)); },
    get url() {
      const enlace = limpio(this.enlace_maps);
      if (enlace) return this.enlaceErrado ? "" : enlace;
      if (!this.completa || this.sectorContradictorio) return "";
      const via = this.sinNomenclatura ? "" : this.via;
      if (!via && !limpio(this.barrio)) return "";
      return busqueda([via, limpio(this.barrio), limpio(this.municipio), "Tolima", "Colombia"].filter(Boolean).join(", "));
    },
  }));
});
