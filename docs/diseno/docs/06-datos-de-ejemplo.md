# 06 · Datos de ejemplo (los del mockup)

Úsalos para un comando `seed` o fixtures. Los valores entre corchetes (`[Cliente 1]`, `[Celular]`) son marcadores: invéntalos.
Fecha de referencia del mockup: **sábado 19 de diciembre de 2026**. (En la tabla de Despachos aparecen fechas 2026-12-23: es un detalle del mockup; usa la fecha del día.)

## Usuarios

| Usuario | Rol |
|---|---|
| Will | Super admin |
| usuario x | Gestión |

## Productos

| ID | Nombre | Tipo | Unidad | Costo |
|---|---|---|---|---|
| 1 | PAQUETE AREPA 300 X12 UND | Arepas | PAQUETE | $2.000 |
| 2 | MASA AMARILLA SIN SAL KG | Masa | KG | $1.800 |
| 3 | MASA BLANCA POR KG | Masa | KG | *(sin costo → genera alerta)* |

## Empleados

| ID | Nombre | % ganancia | Registrado por |
|---|---|---|---|
| 1 | Carlos [Apellido] | 20% | Will · Super admin |
| 2 | Juan Carlos [Apellido] | 20% | usuario x · Gestión |

## Clientes

| ID | Nombre | Teléfono | Negocio | Dirección |
|---|---|---|---|---|
| 1 | [Nombre] [Apellido] | [Teléfono] | [Nombre negocio] | [Dirección] |
| 2 | [Nombre] [Apellido] | — | — | — |

## Calendario (diciembre 2026)

| ID | Producto | Cant. | Valor | Entrega | Cliente | Empleado | Estado |
|---|---|---|---|---|---|---|---|
| 3 | MASA AMARILLA SIN SAL KG | 3 kg | $5.400 | Lun 22 dic 10:00 a. m. | [Cliente 1] | Carlos | CANCELADO |
| 1 | MASA AMARILLA SIN SAL KG | 5 kg | $9.000 | Mié 23 dic 8:00 a. m. | [Cliente 1] | Carlos | ENTREGADO (sumado a Carlos el 19 dic) |
| 2 | PAQUETE AREPA 300 X12 UND | 20 und | $40.000 | Jue 24 dic 7:30 a. m. | [Cliente 2] | Juan Carlos | ACTIVO |

Popup *Programar pedido* de ejemplo: MASA AMARILLA SIN SAL KG, 8 KG, $14.400, 26/12/2026 9:00 a. m., [Cliente 1], Carlos.

## Despachos del 19 dic (En reparto)

**Carlos** — total $127.000 (20% = $25.400)
- PAQUETE AREPA 300 X12 UND · 50 und · $100.000 · asignado por usuario x
- MASA AMARILLA SIN SAL KG · 10 kg · $18.000 · asignado por usuario x
- MASA AMARILLA SIN SAL KG · 5 kg · $9.000 · origen calendario (pedido #1)

**Juan Carlos** — total $74.400
- PAQUETE AREPA 300 X12 UND · 30 und · $60.000
- MASA AMARILLA SIN SAL KG · 8 kg · $14.400

Total despachado hoy: **$201.400**

## Entregas pendientes

| Vendedor | Día | Despachado | Estado |
|---|---|---|---|
| Juan Carlos | Jue 17 dic | $90.800 (40 paquetes + 6 kg) | En proceso (hace 2 días) |
| Juan Carlos | Vie 18 dic | $70.000 | Pendiente (hace 1 día) |
| Juan Carlos | Sáb 19 dic | $74.400 | Pendiente (hoy) |
| Carlos | Sáb 19 dic | $127.000 | Pendiente (hoy) |

Total pendiente: $362.200. Días 15 y 16 dic: al día.
Crédito registrado: [Cliente 1] · 10 PAQUETE AREPA 300 X12 UND · $20.000 · 17 dic · vendió Juan Carlos.
Cierre del 17 dic: ver caso B en `02-reglas-de-negocio.md` (dinero a recibir $44.640).

## Resumen del negocio (cifras inventadas para el mockup)

- Hoy: despachado $201.400 · recibido $44.640 · por recibir $362.200 · créditos $20.000 · ganancia vendedores $16.160 (pagada, $0 acumulada)
- Diciembre (1–19): ventas $3.477.400 · ganancia vendedores (20%) $695.480 · compras $1.450.000 · nómina $620.000 · gastos $310.000 · **utilidad estimada $401.920**
- Por vendedor: Carlos $1.877.800 · Juan Carlos $1.599.600
- Qué se vende: Arepas 68% ($2.364.632) · Masa 32% ($1.112.768) · devoluciones 3,1% · más vendido PAQUETE AREPA 300 X12
- Promedio diario $183.021
