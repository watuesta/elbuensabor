# 05 · Diseño

Variables listas en `design/tokens.css`. Logo y sus usos en `assets/`.

## Identidad

- **Colores:** vinotinto (#7A0E1D) como primario, dorado (#D4A229) como acento, crema (#F6E3B4) y fondo crema claro (#FBF6EA).
- **Tipografía:** **Montserrat** en toda la app: 700 en títulos de vista, títulos de modal y título de la barra móvil; 400/500/600/700 en lo demás. Los títulos usaban Lobster (la fuente de la marca, que aún se ve en el mockup); se cambió por legibilidad. Etiquetas de KPI y encabezados de tabla en MAYÚSCULAS pequeñas con tracking.
- **Cifras:** dinero y totales usan la clase `.dinero` (tamaños en `tokens.css`): 17 px en tablas y listas, 19 px en líneas, 21 px en totales, hasta 30 px en tarjetas de resumen y 40 px en «Debe entregar»; 15 px en Reportes (solo pantalla). No va en fechas, teléfonos ni códigos, ni en cifras dentro de una frase.
- **Logo:** `assets/logo-sello.png` (sello circular) arriba del sidebar desktop. `assets/chef-icono.png` (el chef) como icono: rail de tablet, barra móvil, encabezado de modales y favicon.

## Componentes recurrentes

| Componente | Cómo se ve |
|---|---|
| Sidebar | Fondo vinotinto, grupos con título dorado en mayúsculas, links crema con icono de línea; activo = fondo dorado + texto vinotinto. Tarjeta de usuario abajo. |
| Encabezado de vista | Miga de pan pequeña + título vinotinto en negrita + acciones a la derecha (botón dorado "+ Nuevo …"). |
| KPI | Tarjeta blanca con etiqueta en mayúsculas y valor grande en negrita. Un KPI destacado por vista en fondo vinotinto y texto crema. |
| Combobox con autocompletar | Input con lupa y chevron; lista desplegable con avatar/iniciales, coincidencia resaltada en negrita, fila activa en crema, ayuda de teclado (↑↓, Enter). En cliente: última opción "+ Crear cliente «texto»". |
| Stepper | − [valor] + con fondo crema en los botones; unidad dentro (KG, und). |
| Tabla | Encabezado crema con texto vinotinto en mayúsculas; filas con separador fino; acciones como botones cuadrados: editar (borde crema) y eliminar (fondo rosado, icono rojo). |
| Pastillas de estado | ACTIVO (dorado), ENTREGADO (vinotinto con ✓), CANCELADO (gris, texto tachado en el calendario), FESTIVO (rosado), Pendiente / En proceso / Recibido. |
| Formulario lateral | En desktop, tarjeta a la derecha con encabezado vinotinto ("Nuevo producto", "* obligatorio"). En tablet y móvil se abre como pantalla/hoja. |
| Modal | Encabezado vinotinto con chef + título en negrita + botón cerrar; cuerpo blanco; pie con Cancelar (borde) y acción principal. Móvil: bottom sheet con scroll interno y botones fijos. |
| Barra de acción | Franja crema fija abajo con resumen y botón primario (Despachar). |
| Alertas | Rosadas con icono de triángulo (críticas) o crema con icono de info. |
| Campos obligatorios | Asterisco rojo pegado a la etiqueta (no en línea aparte). Opcionales: "(opcional)" en gris. |

## Gráficos (Resumen del negocio)

- Barras verticales finas con extremos redondeados; día actual en #A51D2D con valor encima; resto en tono tenue; festivos en #E3D3AE con leyenda.
- Barra apilada Arepas/Masa con #A51D2D y #C9961F y 2px de separación; etiquetas directas con % y $.
- Un solo eje; tooltip al pasar el mouse en cada barra.

## Accesibilidad

- Contraste: texto crema sobre vinotinto y vinotinto sobre crema cumplen AA.
- Estados nunca solo por color: siempre con texto (y ✓ / ★ cuando aplica).
- Combobox accesible (rol `combobox`, `aria-expanded`, `aria-activedescendant`) y navegable con teclado.
- Objetivos táctiles ≥ 44 px en móvil.
