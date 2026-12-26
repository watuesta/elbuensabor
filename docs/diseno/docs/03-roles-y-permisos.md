# Roles y permisos — App El Buen Sabor del Tolima

Actualizado: 19 dic 2026 · Will

> Nota: la vista **Resumen del negocio** (KPIs) corresponde a la fila "Resúmenes y KPI": solo Super admin y Admin. Es su pantalla de inicio; Gestión inicia en Despachos e Info en Calendario de pedidos.

La app tiene 4 roles. Cada usuario tiene uno solo, y solo el Super admin crea usuarios y asigna roles.

| Rol | Para quién | En una frase |
| --- | --- | --- |
| Super admin | Dueño de la app | Acceso a todo, incluidos los usuarios y sus roles. |
| Admin | Administración del negocio | Ve y gestiona todo (operación, finanzas, resúmenes y KPI) menos crear usuarios. Es el único que cambia el porcentaje de un empleado. |
| Gestión | Quien atiende el despacho diario | Registra lo que se entrega a cada empleado, recibe sus cuentas, devoluciones y créditos, y calcula su comisión. |
| Info | Pantalla en la fábrica | Solo proyecta el Calendario de pedidos y agrega pedidos con fecha y hora de entrega. |

## Permisos por vista

“Total” = ver, crear, editar y eliminar. “—” = la vista no aparece en su menú.

| Vista | Super admin | Admin | Gestión | Info |
| --- | --- | --- | --- | --- |
| Despachos | Total | Total | Agregar productos al empleado, editar, eliminar y despachar | — |
| En reparto | Ver | Ver | Ver | — |
| Calendario de pedidos | Total | Total | Crear, editar, asignar al repartidor y cancelar pedidos | Ver en pantalla y crear pedidos |
| Entregas (recibir cuentas) | Total, único que reabre una entrega recibida | Total, sin reabrir | Recibir cuentas, registrar devoluciones y créditos, pagar la comisión acumulada | — |
| Créditos de clientes | Total | Total | Registrar y consultar | — |
| Productos | Total | Total | Ver, buscar y crear | — |
| Empleados | Total | Total, único que cambia el porcentaje | Crear y editar datos, sin cambiar el porcentaje | — |
| Clientes | Total | Total | Buscar, crear y editar | Buscar |
| Compras | Total | Total | — | — |
| Nómina | Total | Total | — | — |
| Gastos | Total | Total | — | — |
| Resúmenes y KPI | Ver | Ver | — | — |
| Usuarios | Total: crear usuarios y asignar roles | Ver la lista | — | — |

## Super admin

Tiene acceso a todas las vistas y acciones de la app.

- Todo lo que puede hacer el Admin.
- Crear, editar y desactivar usuarios.
- Asignar y cambiar el rol de cada usuario.
- Es el único que ve y cambia la gestión de usuarios.

## Admin

Ve y gestiona todo el negocio, pero no crea usuarios ni asigna roles.

- **Operación:** todo lo que hace Gestión (Despachos, En reparto, Calendario de pedidos y Entregas).
- **Finanzas:** Compras, Nómina (pago a empleados) y Gastos.
- **Resúmenes y KPI:** ventas del día y del mes, ingresos, gastos, comisiones pagadas y acumuladas, créditos por cobrar.
- **Gestión:** Productos, Empleados y Clientes.
- **Porcentaje de ganancia:** es el único rol, junto con el Super admin, que cambia el porcentaje de un empleado.
- **Usuarios:** ve la lista, pero no crea usuarios ni cambia roles.

## Gestión

Gestiona las ventas del día: lo que sale con cada empleado, lo que vuelve y el dinero que entrega.

### 1. Despachar al empleado (vista Despachos)

1. Busca y elige al empleado con el buscador con autocompletar.
2. Agrega productos y cantidades. Ej.: 10 PAQUETE AREPA 300 y 10 KG de masa.
3. La fecha se guarda sola y cada ítem registra quién lo asignó.
4. Puede editar o eliminar ítems antes de despachar.
5. **Despachar** marca los productos como entregados. El pedido pasa a En reparto.

### 2. Pedidos del calendario (vista Calendario de pedidos)

- Crea, edita y cancela pedidos con producto, cantidad, fecha y hora de entrega, cliente y empleado.
- **Asignar al repartidor** cambia el pedido de ACTIVO a ASIGNADO y lo suma a las cuentas del día de ese empleado.
- Un pedido CANCELADO no se asigna a nadie y se descarta.

### 3. Recibir cuentas, devoluciones y créditos (vista Entregas)

Cuando el empleado regresa, Gestión registra el cierre de su cuenta:

1. Navega día por día y ve todo lo pendiente por recibir, también de días anteriores. Cada día sin entregar aparece con su antigüedad (“hace 2 días”).
2. Elige el vendedor y el día que va a cerrar. Puede cerrar un día a la vez o **recibir varios días juntos**.
3. **Devoluciones:** por cada producto registra cuántas unidades devolvió. El sistema descuenta su valor del total vendido y recalcula la ganancia del vendedor.
4. **Ventas a crédito:** registra lo que un cliente quedó debiendo (detalle abajo). Ese valor se descuenta de lo que entrega el vendedor.
5. **Ganancia del vendedor:** se calcula sola y se paga en la entrega; lo que no alcance queda acumulado.
6. Registra el **monto recibido** y el medio de pago (efectivo, transferencia o mixto). El sistema muestra la diferencia contra lo esperado.
7. **Recibir cuenta** cierra ese día del vendedor.

**Ventas a crédito.** Cuando un cliente se lleva productos y queda debiendo (ej.: 10 PAQUETE AREPA 300 X12), Gestión registra:

- **Cliente:** se busca con autocompletar por nombre o negocio. Si no existe, se crea en el momento desde el mismo buscador (“Crear cliente…”) con nombre, apellido y teléfono opcional, sin salir de la cuenta. Al **programar un pedido** ese mismo recuadro tiene «Agregar dirección» (los campos de Clientes; también para Info).
- **Valor de la deuda** en COP.
- **Fecha** de la venta a crédito (por defecto, el día que se está cerrando).
- **Detalle** opcional de lo que se llevó.

Cada crédito queda asociado **al cliente y al vendedor**. Se puede editar o quitar antes de cerrar la cuenta.

**Trazabilidad.** Cada vendedor tiene un estado de cuenta por día con lo despachado, los créditos y el estado (pendiente, en proceso o recibido). Así no se pierde nada cuando entrega cuentas de varios días juntos:

- Los días sin entregar se acumulan y se ven con su valor y antigüedad.
- Los créditos de clientes por cobrar se acumulan por cliente y por vendedor, con su fecha.
- La ganancia no pagada se acumula y se ve junto a la cuenta del vendedor.

### 4. Comisión del empleado

- La comisión se calcula sola en una casilla, con el porcentaje del empleado sobre lo vendido.
- La ganancia se **paga en la entrega** (no se elige). Si lo cobrado no alcanza, o viene de la vista Ventas, queda acumulada y se ve junto a la cuenta del empleado.
- Gestión **no puede cambiar el porcentaje**. Solo lo cambia un Admin o el Super admin.

Cálculos:

- Vendido = valor entregado − valor devuelto
- Comisión = vendido × porcentaje del empleado
- Dinero a recibir = vendido − créditos a clientes − comisión pagada hoy

Ejemplo: Carlos vendió $127.000, un cliente le quedó debiendo $9.000 y su comisión del 20% es $25.400. Se queda su ganancia y entrega $92.600.

### 5. Datos que también gestiona

- **Empleados:** crea y edita sus datos, y cada registro guarda quién lo creó. No cambia el porcentaje.
- **Clientes:** busca, crea y edita.
- **Productos:** los ve, busca y crea (con su costo). No los edita ni los elimina.

## Info

Es un usuario pensado para una pantalla en la fábrica: inicia sesión y ve solo el Calendario de pedidos.

- Ve el calendario y la lista de pedidos con su fecha y hora de entrega, cliente, empleado y estado.
- Agrega pedidos nuevos con producto, cantidad, fecha y hora de entrega, cliente y empleado. Cada pedido queda registrado a nombre del usuario Info.
- Busca clientes al crear un pedido.
- No ve valores en dinero, no entrega pedidos al empleado, no los cancela y no entra a ninguna otra vista.

## Reglas generales

- **Registro de autoría:** todo lo que se crea o edita guarda el usuario y la fecha y hora. Aplica a despachos, pedidos, cuentas recibidas, créditos, empleados, clientes y productos.
- **Menú por rol:** cada usuario solo ve en el menú las vistas a las que tiene acceso. Entrar por enlace directo a otra vista devuelve “sin permiso”.
- **Reabrir una entrega recibida:** solo Super admin, con un comentario obligatorio. Mientras está reabierta, nadie más la cambia ni la recibe.
- **Cambio de porcentaje:** solo Admin y Super admin. El cambio aplica desde ese momento, sin recalcular comisiones ya pagadas o acumuladas.
- **Buscadores:** todos los campos para elegir empleado, producto o cliente son desplegables con búsqueda y autocompletar.
- **Inicio de sesión:** cada persona entra con su propio usuario. Un usuario desactivado no puede entrar.

## Preguntas abiertas

- [ ] ¿La comisión se calcula sobre todo lo vendido o solo sobre lo cobrado (sin los créditos a clientes)?
- [ ] ¿Quién registra el pago de un crédito cuando el cliente paga después: Gestión o Admin?
- [ ] ¿La pantalla Info muestra el Calendario de pedidos u otra vista? (Se asumió el calendario.)
- [ ] ¿Gestión puede eliminar empleados y clientes, o solo crearlos y editarlos?
- [ ] ¿El pago de la comisión acumulada se hace en Recibir cuentas (Gestión) o en Nómina (Admin)?
