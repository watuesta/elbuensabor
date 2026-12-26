# 01 · Vistas

Cada vista tiene capturas en `mockup/<carpeta>/` en tres tamaños: `desktop` (1440 px), `tablet` (834 px) y `mobile` (390 px). Al lado de cada captura hay un `.html` estático.

## Navegación (común a todas)

- **Desktop:** sidebar vinotinto fijo a la izquierda (≈264 px) con el logo-sello arriba, grupos de links y, abajo, la tarjeta del usuario (avatar con inicial, nombre y rol). Link activo: fondo dorado y texto vinotinto.
- **Tablet:** rail vertical de iconos (≈84 px), con el chef como icono arriba y el avatar abajo.
- **Móvil:** barra superior vinotinto con botón hamburguesa, título de la vista en Montserrat y el chef a la derecha.

Grupos del menú, en orden (cada rol ve solo los suyos, ver `03-roles-y-permisos.md`):

| Grupo | Vistas |
|---|---|
| INICIO | Resumen del negocio |
| OPERACIÓN | Despachos · En reparto · Calendario de pedidos · Entregas |
| GESTIÓN | Productos · Empleados · Clientes |
| FINANZAS | Compras · Nómina · Gastos *(sin mockup todavía)* |
| SISTEMA | Usuarios |

Cada vista lleva una miga de pan pequeña (`Operación / Despachos`) sobre el título en Montserrat.

---

## 01 · Resumen del negocio — `mockup/01-resumen/`

Pantalla de inicio **solo para Admin y Super admin**. Muestra el negocio "en vivo".

- Encabezado: "En vivo · sábado 19 dic 2026 · actualizado hace 1 min" y pestañas de periodo **Hoy / Semana / Mes**.
- Fila de 5 KPI: **Despachado hoy** (destacado en vinotinto, "2 vendedores en reparto"), **Recibido hoy** (cuentas cerradas), **Por recibir de vendedores** (n.º de cuentas y la más vieja), **Créditos por cobrar** (n.º de clientes), **Ganancia vendedores hoy** (pagada / acumulada).
- **Ventas por día del mes:** barras verticales; hoy resaltado, festivos en color tenue, línea/valor de promedio diario.
- **Diciembre en números:** ventas del mes − ganancia vendedores − compras de insumos − nómina pagada − gastos = **Utilidad estimada** (tarjeta dorada).
- **Ventas por vendedor:** barra por vendedor con su total del mes y lo que tiene por recibir.
- **Qué se vende:** barra apilada Arepas vs Masa (% y $), devoluciones del mes (% del despachado) y los 3 productos más vendidos (en pesos).
- **Para atender:** alertas con icono, cada una enlaza a la vista donde se resuelve: vendedor con N días sin entregar, crédito sin pagar, pedido de mañana sin asignar al repartidor, festivo próximo, producto sin costo.
- **Próximos pedidos** del calendario (incluye festivos) con link "Ver calendario".
- Pie: "Cifras de ejemplo para el mockup".

## 02 · Despachos — `mockup/02-despachos/`

Donde Gestión arma lo que sale con cada empleado. Prioridad: **rapidez**.

- Arriba a la derecha: fecha del día y botón **Exportar**.
- **Empleado:** combobox con autocompletar (en el mockup, escrito "Car" muestra Carlos y Juan Carlos resaltando la coincidencia; ayuda "↑↓ para elegir · Enter para seleccionar"). En tablet aparece junto a una pastilla "Comisión 20%".
- KPI: **Ítems despachados**, **Total entregado**, **A pagar (20%)** (destacado).
- **Agregar producto:** combobox de producto + stepper de cantidad (− / +) + subtotal calculado + botón **Agregar**. "Enter para agregar · la fecha se asigna automáticamente". Chips de **Frecuentes** para agregar en un clic.
- **Entregado** (tabla): fecha, producto, cantidad, total, **asignado por** (usuario o etiqueta `calendario` si vino de un pedido del calendario), acciones **Editar** y **Eliminar**. Fila de total con "20% a pagar".
- Barra inferior fija: "3 productos listos para entregar a Carlos", totales y botón **Despachar** → marca todo como entregado y pasa a **En reparto**. Los pedidos del calendario ya figuran como asignados. Se pueden editar después.

## 03 · En reparto — `mockup/03-en-reparto/`

Lo que cada empleado tiene en la calle hoy.

- Filtros: empleado (combobox) y fecha.
- KPI: **Pedidos en reparto** y **Total despachado hoy**.
- Una **tarjeta por empleado**: avatar, nombre, "Despachado 19 dic 2026 · por Will", estado "En reparto", lista de productos con cantidad y valor (los del calendario llevan etiqueta `calendario`) y franja inferior **Total entregado**.
- **No se muestra el porcentaje de comisión** en esta vista.

## 04 · Calendario de pedidos — `mockup/04-calendario-pedidos/`

Pedidos programados para fecha y hora futuras.

- Botón **+ Programar pedido** (abre el popup). En móvil es un botón flotante.
- Pestañas: **Calendario pedidos** y **Asignados** (contador). *Asignados* lista **solo** los pedidos que entraron por el calendario y ya se le asignaron al repartidor.
- Calendario mensual con navegación ‹ ›, leyenda (Activo, Asignado, Cancelado, Festivo) y pedidos dentro del día como chips por estado (cancelado tachado).
- **Festivos de Colombia automáticos:** celda rosada, chip "★ Festivo · Navidad". En móvil se marcan con ★ y hay una lista "Festivos de Colombia (automático)" bajo el calendario.
- **Pedidos programados** (tabla/tarjetas): filtros por estado (Activos —por defecto—, Asignados, Cancelados, Todos) y por empleado y cliente. Columnas: ID, producto (cantidad y valor), entrega (día y hora), cliente (con su dirección, enlace a Google Maps), repartidor, estado, acciones. En móvil, repartidor, cliente y dirección van cada uno en su línea.
  - ACTIVO → **Asignar al repartidor**, Editar, Cancelar.
  - ASIGNADO → Ver (ojo).
  - CANCELADO → "Descartado", sin acciones.
- Nota con la regla de "Asignar al repartidor" (ver reglas de negocio).

## 05 · Popups del calendario — `mockup/05-popups-calendario/`

Modales centrados en desktop/tablet; hoja inferior (bottom sheet) en móvil con botones fijos abajo. Encabezado vinotinto con el chef, título en Montserrat y botón cerrar.

- **Ver despacho** (`ver-despacho-*`): empleado, estado, fecha de despacho, despachado por, productos (cantidad, valor, "Asignado … por usuario/calendario"), total entregado y a pagar al empleado. Botones **Cerrar** y **Editar despacho**.
- **Editar despacho** (`editar-despacho-*`): empleado (combobox), fecha, una fila por producto (combobox + stepper + valor + eliminar), **+ Agregar producto**, totales recalculados, **Motivo del cambio (opcional)**. Botones **Cancelar** y **Guardar cambios**.
- **Programar pedido** (`programar-pedido-*`): ID automático, estado ACTIVO al crearlo, producto (combobox; muestra tipo, unidad y precio), cantidad (stepper con unidad), valor estimado (cantidad × costo), fecha (date picker) y hora (time picker) de entrega, cliente (combobox con "Crear cliente…"), empleado que lo entrega (combobox, opcional: se puede asignar después), "Quedará registrado por Will · Super admin". Botones **Cancelar** y **Programar pedido**.

## 06 · Entregas — `mockup/06-entregas/`

Antes "Recibir cuentas". Cierre de la cuenta de cada vendedor. Es la vista más compleja: leer `02-reglas-de-negocio.md`.

- Navegador de días (‹ fecha › **Hoy**) y tira de 5 días con su estado ("✓ al día", "1 pend.", "2 pend.").
- Alerta: "Juan Carlos lleva 3 días sin entregar cuentas (17, 18 y 19 dic) · $235.200" con botón **Recibir los 3 días juntos**.
- **Por recibir:** pestañas *Este día* / *Todo pendiente*, buscador de vendedor y un grupo por vendedor con cada día pendiente (antigüedad "Hace 2 días", valor). Total despachado pendiente.
- **Detalle del día elegido** (vendedor + fecha), en 3 pasos:
  1. **Devoluciones:** por producto, entregado / devuelto (stepper) / vendido / total. Total vendido.
  2. **Ventas a crédito:** créditos ya registrados (editar/eliminar) y formulario: cliente (combobox con "Crear cliente «Tien…»"), valor de la deuda, fecha, detalle. Botón **Agregar crédito**.
  3. **Cerrar la cuenta:** total vendido − créditos − ganancia del vendedor (se paga en la entrega; no se elige) = **Dinero a recibir**; medio de pago (Efectivo / Transferencia / Mixto). El monto no se escribe: se recibe exactamente lo que debe entregar. Botón **Recibir cuenta del 17 dic**.
- **Estado de cuenta del vendedor:** por día (despachado, créditos, estado: En proceso / Pendiente / Recibido), créditos de clientes por cobrar y ganancia acumulada sin pagar.

> En **Productos, Empleados, Clientes, Usuarios y Finanzas** el formulario ya no es lateral como en el mockup: crear y editar abren un popup con el diseño de marca (pedido de Will, 22 dic 2026).

## 07 · Productos — `mockup/07-productos/`

KPI (n.º de productos, tipos). Buscador. Tabla: ID, producto, tipo (pastilla Arepas/Masa), unidad, costo unitario, Editar/Eliminar. Formulario **Nuevo producto**: ID automático, nombre*, tipo* (botones Masa / Arepas), unidad de medida (se asigna sola: Masa → KG, Arepas → PAQUETE), costo unitario (COP)*. En móvil, lista de tarjetas.

## 08 · Empleados — `mockup/08-empleados/`

KPI (empleados, ganancia promedio). Aviso "Pueden registrar empleados: Super admin, Admin y Gestión". Tabla: empleado (con "#1 · Registrado por Will · Super admin"), celular, nacimiento, ganancia %, acciones. Formulario **Nuevo empleado**: ID automático, primer nombre*, segundo nombre (opcional), primer apellido*, segundo apellido (opcional), celular*, fecha de nacimiento (opcional, date picker), porcentaje de ganancia* ("Se usa para calcular lo que se le paga al empleado"; editable solo por Admin/Super admin), "Quedará registrado por …".

## 09 · Clientes — `mockup/09-clientes/`

KPI (clientes, con negocio). Buscador por cliente o negocio. Tabla: ID, cliente, teléfono, negocio, dirección del negocio, acciones. Formulario **Nuevo cliente**: ID automático, primer nombre*, segundo nombre (opc.), primer apellido*, segundo apellido (opc.), teléfono (opc.), nombre del negocio (opc.), dirección del negocio (opc.).

La dirección ya no es un solo texto (pedido de Will, dic 2026): **Con nomenclatura** (tipo de vía*, número*, cruce*, placa*, cada uno con Sur/Este opcional; local/piso/apartamento, barrio, municipio* —viene «Ibagué»—, indicaciones, enlace de Google Maps) o **Sin nomenclatura** (municipio* y barrio/vereda o indicaciones). Muestra «Así queda» y el botón **Probar en el mapa** (Maps URLs, sin API key): usa el enlace pegado o busca vía, barrio, municipio, Tolima y Colombia.

## 10 · Usuarios — `mockup/10-usuarios/`

Solo Super admin gestiona (Admin solo ve la lista). KPI (activos, roles). Buscador y filtro Activos. Tabla: usuario, correo, rol (pastilla), estado, Editar / Desactivar. Formulario **Nuevo usuario**: nombre, correo, rol, interruptor Activo ("El usuario recibe un enlace para crear su contraseña"). Tarjeta "Qué puede hacer cada rol" (debajo del listado). **Falta el rol Info en el mockup** (ver pendientes).

## Sin mockup (por diseñar)

Compras, Nómina, Gastos, la pantalla del rol Info, login y recuperación de contraseña, y la gestión del cobro posterior de créditos.
