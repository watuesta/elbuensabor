# CLAUDE.md

`Antes de trabajar en la interfaz o en las reglas de negocio, lee en el README.md la sección «Reglas de negocio y cálculos» y la de la vista que vayas a tocar.`

`Si una regla de negocio no está definida, no la inventes: pregúntame o deja la decisión aislada y marcada con TODO(decidir).`

Guía para Claude Code en el proyecto **elbuensabor**.

## Stack
- Backend: Django + Python
- Base de datos: PostgreSQL
- Despliegue: Docker sobre un NAS Synology (autoalojado)
- Repo en GitHub, trabajo por SSH

## Flujo de trabajo
- Nunca trabajes directamente en `main`: crea una rama por función o arreglo
  (`feat/...`, `fix/...`).
- Cada rama nueva sale de `main` actualizado (`git pull` antes de crearla) y su
  PR apunta directo a `main`. No encadenes PRs uno sobre otro: si un cambio
  depende de otro que aún no está fusionado, espera a que se fusione y luego
  crea la rama desde `main`.
- Después de que yo fusione un PR, actualiza `main` en local y, con mi
  aprobación, borra la rama en local y en GitHub.
- Haz commits pequeños, uno por cambio lógico, con mensajes en español.
- Solo haz commit, push o PR cuando yo lo pida explícitamente.
- Antes de crear los commits, hacer push y crear el PR, actualiza el stack de
  Docker local para que yo haga las pruebas. Solo cuando yo apruebe puedes
  continuar.
- Antes de abrir un PR, corre los tests y revisa los cambios con code-review.
- Si el cambio afecta lo que hace la app, cómo se instala o cómo se despliega,
  actualiza el `README.md` en la misma rama antes de crear el PR, sin esperar a
  que te lo pida.
- Para funciones nuevas, usa feature-dev. Para interfaces y gráficas, usa
  frontend-design.
- Si el cambio es grande o ambiguo, propón primero un plan y espera mi
  aprobación antes de editar archivos.

## Seguridad
- Nunca subas `.env`, credenciales de Postgres, `SECRET_KEY`, volúmenes de
  datos (`pgdata/` o similares) ni dumps (`*.sql`, `*.dump`).
- Lee la configuración sensible desde variables de entorno. Mantén un
  `.env.example` con los nombres de las variables y sin valores reales.
- Antes del primer commit, verifica que el `.gitignore` cubra todo lo anterior.
- Los datos de peso y alimentación son personales: no los imprimas en logs
  ni los pongas en ejemplos o tests con datos reales.

## Código
- Sigue las convenciones de Django (apps separadas, modelos con migraciones,
  vistas simples).
- Cada cambio en modelos debe incluir su migración.
- Escribe tests para la lógica nueva y no rompas los existentes.
- No agregues dependencias sin avisarme y sin actualizar `requirements.txt`.
- Prefiere soluciones simples sobre abstracciones innecesarias.

## Comunicación
- Respóndeme en español.
- Explica brevemente qué vas a cambiar antes de hacerlo.
