# 02 · Reglas de negocio

Fuente de verdad para los cálculos. Los ejemplos numéricos sirven como casos de prueba.

## Flujo del día

```
Calendario (pedido ACTIVO) ──"Asignar al repartidor"──┐
                                                     ▼
Despachos (ítems del empleado, hoy) ──"Despachar"──► En reparto ──► Entregas (cerrar la cuenta del día)
                                                                     · devoluciones
                                                                     · ventas a crédito
                                                                     · comisión: se paga en la entrega
                                                                     · dinero recibido
```

## Productos

- Tipo `MASA` → unidad `KG`; tipo `AREPAS` → unidad `PAQUETE`. La unidad se asigna sola según el tipo.
- `costo_unitario` en COP, entero. El valor de una línea = cantidad × costo unitario del producto **en el momento** de registrarla (guardar el precio en la línea para no alterar históricos).

## Despachos

- Un despacho es de **un empleado y un día**. La fecha se asigna automáticamente.
- Cada ítem guarda producto, cantidad, precio unitario, total, quién lo asignó y origen (`MANUAL` o `CALENDARIO`).
- Mientras no se despache, los ítems se pueden editar y eliminar.
- **Despachar**: el despacho pasa a estado `EN_REPARTO`, los ítems quedan como entregados y los pedidos del calendario incluidos ya figuran como asignados. Después de despachar se puede seguir editando (popup *Editar despacho*, con motivo del cambio opcional que queda en auditoría).
- En la vista Despachos se muestra "A pagar (20%)" = total × porcentaje del empleado como referencia.

## Calendario de pedidos

- Campos: ID automático, producto, cantidad, fecha y hora de entrega, cliente, empleado, estado.
- Estados: `ACTIVO` (al crear) → `ASIGNADO` o `CANCELADO` (en el código `ASIGNADO` se guarda como `ENTREGADO`). No hay vuelta atrás desde CANCELADO.
- **Asignar al repartidor**: pasa de ACTIVO a ASIGNADO y **suma el pedido a las cuentas del día de ese empleado** (agrega un ítem con origen `CALENDARIO` a su despacho del día; si no existe, lo crea).
  - Ej.: Carlos tenía 50 paquetes + 10 kg; con el pedido #1 (5 kg) quedó con 50 paquetes + 15 kg.
- El empleado es **opcional al programar**, pero obligatorio para asignarlo: sin repartidor el pedido sigue ACTIVO y la app pide asignarlo.
- Un pedido CANCELADO no se asigna a nadie y se descarta.
- La pestaña **Asignados** del calendario muestra **solo** pedidos que vinieron del calendario y ya se asignaron. El total de lo despachado a cada empleado se ve en **En reparto**, no aquí.
- **Festivos de Colombia** se calculan automáticamente (`holidays.Colombia(years=…)`) y se marcan en el calendario; en el mockup: 8 dic Inmaculada Concepción, 25 dic Navidad, 1 ene Año Nuevo.

## Entregas (recibir cuentas)

Cada combinación **vendedor + día despachado** es una "cuenta del día" con estado `PENDIENTE` → `EN_PROCESO` → `RECIBIDA`.

Una cuenta recibida solo la reabre el **Super admin**, con un comentario. Deja de contar hasta que se recibe otra vez y entonces vuelve a contar en su **fecha original**, con el porcentaje que ya se le había aplicado.

- Se navega día por día y se ven también los días anteriores sin entregar, con su antigüedad ("hace 2 días").
- Se puede cerrar un día a la vez o **varios días juntos** (una recepción que cubre varias cuentas).
- **Devoluciones**: por producto, unidades devueltas (≤ entregadas). Valor devuelto = devueltas × precio unitario de la línea.
- **Ventas a crédito**: cliente (combobox con creación al vuelo: nombre, apellido, teléfono opcional), valor de la deuda (COP), fecha (por defecto el día que se cierra), detalle opcional. Cada crédito queda asociado **al cliente y al vendedor**. Se puede editar o quitar antes de cerrar.
- **Comisión** se calcula sola y se **paga en la entrega**: se la queda de lo cobrado. Si no alcanza (créditos), lo que falta queda en la cuenta del vendedor. (Antes se elegía «Pagar hoy» o «Acumular»; se quitó en dic 2026.)
- Solo se elige el **medio de pago** (efectivo, transferencia, mixto): se da por recibido exactamente lo que debe entregar, porque en el negocio la cuenta siempre se cierra cuadrada. (Antes se escribía el monto y se mostraba la diferencia; se quitó en dic 2026.)
- **Recibir cuenta** cierra el día (o los días) del vendedor. Queda auditoría.

### Fórmulas

```
vendido          = valor entregado − valor devuelto
comision         = vendido × porcentaje_del_empleado          (porcentaje guardado en la cuenta)
dinero_a_recibir = vendido − créditos_a_clientes − comisión_pagada_hoy
monto_recibido   = dinero_a_recibir
```

> **Pendiente de confirmar:** si la comisión se calcula sobre todo lo vendido o solo sobre lo cobrado (vendido − créditos). El mockup de Entregas calcula 20% sobre lo vendido ($80.800 × 20% = $16.160). Deja el cálculo en una sola función para cambiarlo fácil.

### Casos de prueba

**A · Carlos (ejemplo de la especificación de roles)**
vendido $127.000 · crédito $9.000 · 20% → comisión $25.400
- Entrega **$92.600** (se queda sus $25.400)

**B · Juan Carlos, cuenta del jueves 17 dic (mockup Entregas)**
- PAQUETE AREPA 300 X12 UND: entregado 40 und, devuelto 5 → vendido 35 × $2.000 = $70.000
- MASA AMARILLA SIN SAL KG: entregado 6 kg, devuelto 0 → $10.800
- Total vendido **$80.800** (− $10.000 devuelto)
- Crédito [Cliente 1] 10 paquetes: **− $20.000**
- Ganancia 20%: **− $16.160**
- Dinero a recibir **$44.640** · recibido $44.640

**C · Pendientes de Juan Carlos**: 17 dic $90.800 + 18 dic $70.000 + 19 dic $74.400 = **$235.200**; con Carlos ($127.000) el total despachado pendiente es **$362.200**.

## Trazabilidad

- Estado de cuenta por vendedor y día: despachado, créditos y estado.
- Créditos por cobrar acumulados por cliente y por vendedor, con fecha.
- Ganancia no pagada acumulada visible junto a la cuenta del vendedor.

## Resumen del negocio (KPIs)

| KPI | Cálculo |
|---|---|
| Despachado hoy | Σ total de despachos del día (EN_REPARTO o posteriores) |
| Recibido hoy | Σ monto recibido en recepciones del día |
| Por recibir | Σ valor de cuentas PENDIENTE/EN_PROCESO (cualquier fecha) y antigüedad de la más vieja |
| Créditos por cobrar | Σ créditos sin pagar, n.º de clientes |
| Ganancia vendedores | Σ comisión del periodo, separada en pagada y acumulada |
| Ventas del mes / por día | Σ vendido (entregado − devuelto) por fecha de despacho |
| Utilidad estimada | ventas − ganancia vendedores − compras − nómina − gastos (fórmula supuesta: **confirmar**) |
| Devoluciones del mes | valor devuelto / valor despachado |

Periodos: Hoy, Semana, Mes. "En vivo": refresco periódico (p. ej. HTMX `hx-trigger="every 60s"`).

## Generales

- Auditoría en todo: usuario y fecha/hora de creación y edición.
- Cambiar el porcentaje de un empleado aplica desde ese momento; no recalcula comisiones ya pagadas o acumuladas.
- Usuario desactivado no puede entrar.
