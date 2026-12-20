# CLAUDE.md — App interna "Arepas El Buen Sabor del Tolima"

Esta carpeta es el **paquete de diseño** de una app web interna para una fábrica de arepas en Colombia.
Contiene el mockup aprobado (capturas + HTML estático de cada vista en desktop, tablet y móvil) y la
especificación funcional. Tu trabajo es **construir la app en Django** a partir de esto.

Idioma: toda la interfaz, los textos, los mensajes y los nombres visibles van en **español (Colombia)**.
El código (modelos, variables, funciones) puede ir en español o inglés, pero sé consistente; se recomienda
español para los modelos de dominio (`Despacho`, `Pedido`, `Entrega`…) porque así habla el negocio.

## Cómo leer este paquete (en este orden)

1. `docs/01-vistas.md` — qué hace cada pantalla, sus campos y acciones, y qué captura mirar.
2. `docs/02-reglas-de-negocio.md` — el flujo despacho → reparto → entrega de cuentas, créditos, comisión, festivos. **Es la fuente de verdad de los cálculos.**
3. `docs/03-roles-y-permisos.md` — 4 roles (Super admin, Admin, Gestión, Info) y la matriz de permisos por vista.
4. `docs/04-modelo-de-datos.md` — propuesta de modelos Django y relaciones.
5. `docs/05-diseno.md` + `design/tokens.css` — colores, tipografía, componentes y breakpoints.
6. `docs/06-datos-de-ejemplo.md` — los datos que aparecen en el mockup (úsalos para fixtures/seed).
7. `docs/07-pendientes-y-preguntas.md` — lo que NO está decidido. No inventes respuestas: pregunta o deja un `TODO` visible.

`mockup/<NN-vista>/desktop.png | tablet.png | mobile.png` son las capturas. Al lado de cada PNG hay un
`.html` estático con el mismo diseño (estilos en línea, sin JavaScript). Ábrelos para copiar estructura,
medidas y estilos exactos al pasar a plantillas Django. Las imágenes del logo están en `assets/`.

> El HTML del mockup es una referencia visual, no código de producción: está hecho con estilos en línea
> y datos fijos. Conviértelo en plantillas Django con herencia (`base.html` + parciales), CSS con las
> variables de `design/tokens.css` y datos reales.

## Stack sugerido (confirmar con Will antes de fijarlo)

- **Django 5.x**, Python 3.12, PostgreSQL (SQLite en desarrollo).
- Plantillas Django renderizadas en servidor. Para interactividad ligera (comboboxes con autocompletar,
  modales, stepper de cantidades, recálculo de totales) se sugiere **HTMX + Alpine.js**; evitar un SPA.
- `django.contrib.auth` con un campo `rol` en el usuario (modelo de usuario personalizado desde el inicio).
- Festivos de Colombia automáticos con la librería `holidays` (`holidays.Colombia()`, ya aplica Ley Emiliani).
- Despliegue previsto: Docker en un NAS Synology propio, publicado en un subdominio de `watuesta.com`.
- Moneda COP sin decimales, formato `$127.000` (punto de miles). Zona horaria `America/Bogota`, locale `es-CO`.

## Estructura de apps sugerida

```
config/            settings, urls
core/              base.html, sidebar por rol, mixins de permisos, auditoría (creado_por/actualizado_por)
usuarios/          Usuario (AbstractUser + rol), vista Usuarios
catalogo/          Producto
personas/          Empleado, Cliente
operacion/         Despacho, DespachoItem, Pedido (calendario), CuentaDia (Entregas), Devolucion, Credito
finanzas/          Compra, PagoNomina, Gasto        (vistas aún no diseñadas)
tablero/           Resumen del negocio (KPIs, solo Admin y Super admin)
```

## Reglas que no se negocian

- **Todo buscador de empleado, producto o cliente es un combobox con búsqueda y autocompletar**
  (nunca un `<select>` largo ni un input libre). El de cliente permite **crear cliente al vuelo** ("Crear cliente «…»").
- **Agregar registros debe ser rápido**: Enter para agregar, foco que vuelve al buscador, productos frecuentes como chips, stepper de cantidad.
- **Auditoría**: todo lo que se crea o edita guarda usuario y fecha/hora (`creado_por`, `creado_en`, `actualizado_por`, `actualizado_en`). La UI muestra "Registrado por Will · Super admin".
- **Menú por rol**: cada rol ve solo sus vistas; entrar por URL a otra devuelve 403 "Sin permiso". Aplicar en servidor, no solo ocultando links.
- **El porcentaje de ganancia del empleado solo lo cambian Admin y Super admin**, y el cambio no recalcula comisiones pasadas (guardar el porcentaje aplicado en cada cuenta).
- **En reparto no muestra el porcentaje** de comisión, solo productos y total.
- **Montos de dinero se calculan en el servidor** con `Decimal`/enteros; el cliente solo muestra vistas previas.
- **Responsive real**: las tres versiones del mockup (≥1200 desktop con sidebar, ~768–1199 tablet con rail de iconos, <768 móvil con barra superior + menú hamburguesa) son el mismo template adaptado, no tres apps.

## Forma de trabajar sugerida

1. Base: proyecto, usuario con rol, `base.html` con sidebar/rail/topbar, tokens CSS, login.
2. Catálogos: Productos, Empleados, Clientes, Usuarios (CRUD + combobox reutilizable).
3. Operación en el orden del flujo: Despachos → En reparto → Calendario (con festivos y popups) → Entregas.
4. Resumen del negocio (KPIs) cuando ya existan datos reales.
5. Finanzas (Compras, Nómina, Gastos): **no tienen mockup**; proponer diseño siguiendo el mismo sistema y pedir aprobación.

Escribe tests para los cálculos de `docs/02-reglas-de-negocio.md` (hay ejemplos numéricos listos para usar como casos de prueba).
