# Paquete de diseño — App Arepas El Buen Sabor del Tolima

Mockup completo (desktop, tablet y móvil) y especificación de la app interna, listo para entregárselo a Claude Code.

## Cómo usarlo con Claude Code

1. Descomprime esta carpeta dentro del repositorio del proyecto, por ejemplo en `docs/diseno/`.
2. Si el repo todavía no tiene `CLAUDE.md`, copia el de aquí a la raíz. Si ya tiene uno, agrega esta línea:
   `Lee docs/diseno/CLAUDE.md antes de trabajar en la interfaz o en las reglas de negocio.`
3. Pídele algo concreto, por ejemplo:
   - "Lee docs/diseno y propón el plan de implementación por fases."
   - "Implementa la base (usuario con rol, base.html con sidebar responsive y tokens) siguiendo docs/diseno."

## Contenido

| Ruta | Qué es |
|---|---|
| `CLAUDE.md` | Instrucciones para el agente: contexto, stack sugerido, reglas que no se negocian |
| `docs/01-vistas.md` | Cada pantalla: campos, acciones y comportamiento |
| `docs/02-reglas-de-negocio.md` | Flujo, fórmulas y casos de prueba |
| `docs/03-roles-y-permisos.md` | 4 roles y matriz de permisos |
| `docs/04-modelo-de-datos.md` | Modelos Django propuestos |
| `docs/05-diseno.md` · `design/tokens.css` | Sistema visual |
| `docs/06-datos-de-ejemplo.md` | Datos del mockup para seed |
| `docs/07-pendientes-y-preguntas.md` | Lo que falta decidir o diseñar |
| `mockup/NN-vista/*.png` | Capturas de cada vista y popup |
| `mockup/NN-vista/*.html` | HTML estático de cada captura (los links del menú navegan entre vistas) |
| `assets/` | Logo sello y chef |

Mockup original (editable): https://claude.ai/artifact/1L22NUJoZ57wLcTmQBJNb6
