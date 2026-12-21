# Propuesta · Finanzas (Compras, Nómina y Gastos)

Estado: **aprobada por Will el 19 dic 2026**, con estos ajustes: proveedores como catálogo propio,
categoría *Combustible* en gastos, el anticipo se descuenta del siguiente pago, borrado lógico,
medio de pago efectivo o transferencia y sin fotos de facturas por ahora. Ver las respuestas al
final. Las tres vistas no tenían mockup en el paquete de diseño; esta propuesta usa
el mismo sistema visual y el mismo patrón que ya están aprobados en los catálogos (Productos,
Empleados, Clientes): KPIs arriba, lista con buscador y formulario lateral (hoja inferior en móvil).

Abre los `.html` en el navegador (usan el CSS real de la app) o mira las capturas
`<vista>-desktop.png`, `<vista>-tablet.png` y `<vista>-mobile.png`. Los datos son inventados y
cuadran con las cifras del Resumen del mockup: compras $1.450.000, nómina $620.000 y gastos $310.000.

## Común a las tres vistas

- **Solo Admin y Super admin** (como en la matriz de permisos). Gestión e Info reciben «Sin permiso».
- **Selector de mes** (‹ diciembre 2026 ›) arriba a la derecha: la lista, los KPIs y el resumen
  lateral son del mes elegido. Botón **Nuevo …** junto al selector.
- **Lista** con buscador, total del mes al pie y acciones Editar / Eliminar. En móvil, tarjetas.
- **Formulario lateral** con fecha (por defecto hoy), valor en pesos, medio de pago (Efectivo /
  Transferencia) y nota opcional. Queda la auditoría «Registrado por Will · Super admin».
- **Resumen lateral** con barras del mes (por proveedor, por empleado o por categoría).
- **Conexión con el Resumen del negocio:** los totales del mes alimentan «Compras de insumos»,
  «Nómina pagada» y «Gastos» en «Diciembre en números», y por lo tanto la utilidad estimada.

## Compras (`compras.html`)

Compras de insumos para producir (maíz, sal, empaques, gas…).

| Campo | Tipo | Notas |
|---|---|---|
| Fecha | fecha | obligatoria, por defecto hoy |
| Proveedor | texto | obligatorio; sugiere los proveedores ya usados |
| Qué se compró | texto | obligatorio, p. ej. «Maíz amarillo · 10 bultos» |
| Valor | COP | obligatorio |
| Medio de pago | Efectivo / Transferencia | |
| Nota | texto | opcional (n.º de factura) |

KPIs: compras del mes (n.º), proveedor principal, promedio por compra.

## Nómina (`nomina.html`)

Pagos a los **empleados de producción** (tipo *Producción* en Empleados). A los repartidores no se
les paga aquí: su ganancia se paga en Entregas.

| Campo | Tipo | Notas |
|---|---|---|
| Empleado | combobox | obligatorio, solo empleados de producción activos |
| Concepto | Salario / Horas extra / Bonificación / Anticipo / Otro | obligatorio |
| Periodo desde – hasta | fechas | opcionales (p. ej. la semana que se paga) |
| Fecha de pago | fecha | obligatoria, por defecto hoy |
| Valor | COP | obligatorio |
| Medio de pago | Efectivo / Transferencia | |
| Nota | texto | opcional |

KPIs: nómina del mes (n.º de pagos), empleados de producción, anticipos del mes. Resumen lateral:
lo pagado a cada empleado en el mes.

## Gastos (`gastos.html`)

Gastos de funcionamiento que no son insumos ni nómina.

| Campo | Tipo | Notas |
|---|---|---|
| Fecha | fecha | obligatoria, por defecto hoy |
| Categoría | Servicios públicos / Arriendo / Transporte / Mantenimiento / Otro | obligatoria |
| Detalle | texto | obligatorio, p. ej. «Energía de noviembre» |
| Valor | COP | obligatorio |
| Medio de pago | Efectivo / Transferencia | |
| Nota | texto | opcional |

KPIs: gastos del mes (n.º), mayor categoría, promedio por gasto. Resumen lateral: por categoría.

## Preguntas para decidir

1. **Proveedores:** ¿texto libre con sugerencias (propuesto) o un catálogo de proveedores con su
   propia vista y combobox?
2. **Categorías de gastos:** ¿sirve la lista propuesta? ¿Debe poder editarse desde la app?
3. **Conceptos de nómina:** ¿sirve la lista propuesta? ¿Un **anticipo** se descuenta solo del
   siguiente salario o solo se registra?
4. **Eliminar:** ¿borrado real o lógico (como en los catálogos, queda en el historial)? Se propone
   lógico con historial, para no perder rastro de la plata.
5. **Medio de pago:** ¿hace falta «Mixto» como en Entregas, o basta Efectivo / Transferencia?
6. **Foto de la factura:** no se incluye por ahora (requiere guardar archivos en el NAS). ¿La quieres?

## Respuestas de Will (19 dic 2026)

1. Proveedores: catálogo con su propia vista.
2. Categorías: las propuestas más **Combustible**.
3. Conceptos de nómina: los propuestos. El anticipo **se descuenta del siguiente pago**.
4. Eliminar: borrado lógico.
5. Medio de pago: efectivo o transferencia.
6. Por ahora no se guardan imágenes (sin foto de factura).
