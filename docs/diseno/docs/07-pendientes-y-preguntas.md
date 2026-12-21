# 07 · Pendientes y preguntas abiertas

No inventes la respuesta a estas preguntas. Pregúntale a Will o deja la decisión aislada (una función o un setting) y marcada con `TODO(decidir)`.

## Reglas por confirmar

- [ ] ¿La comisión se calcula sobre todo lo vendido o solo sobre lo cobrado (vendido − créditos)? El mockup usa todo lo vendido.
- [ ] ¿La comisión acumulada se paga en Entregas (Gestión) o en Nómina (Admin)?
- [ ] ¿Quién registra el pago de un crédito cuando el cliente paga después (Gestión o Admin) y en qué vista?
- [ ] ¿Gestión puede eliminar empleados y clientes o solo crearlos y editarlos? ¿"Eliminar" debe ser "Desactivar" (borrado lógico)? Se recomienda borrado lógico para no romper históricos.
- [ ] Fórmula de la **utilidad estimada** del Resumen: se supuso ventas − ganancia vendedores − compras − nómina − gastos.
- [ ] ¿La pantalla del rol Info muestra el Calendario de pedidos? (Se asumió que sí, sin valores en dinero.)
- [ ] ¿Avisar en *Programar pedido* cuando la fecha elegida es festivo?

## Por diseñar (no hay mockup)

- [ ] Compras, Nómina y Gastos (vistas separadas en el grupo FINANZAS).
- [ ] Pantalla del rol Info (calendario en pantalla grande, sin montos).
- [ ] Vista Usuarios: agregar el rol **Info** (el mockup solo muestra Super admin, Admin y Gestión).
- [ ] Login, recuperar contraseña y el enlace de "crear contraseña" para usuarios nuevos.
- [ ] Cobro posterior de créditos de clientes.
- [x] Exportar (botón en Despachos): abre el reporte de Despachos del día; CSV para Excel + imprimir/PDF (decidido 2026-12-20).

## Técnicos

- [ ] Confirmar stack (Django + HTMX/Alpine sugerido), base de datos y despliegue en Docker sobre el NAS Synology, con subdominio de watuesta.com (nombre del subdominio por definir).
