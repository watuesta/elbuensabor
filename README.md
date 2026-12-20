# elbuensabor

App web interna de **Arepas El Buen Sabor del Tolima**: despachos a los vendedores, reparto,
calendario de pedidos, cierre de cuentas (entregas), catálogos y resumen del negocio.

El diseño aprobado y la especificación están en [`docs/diseno/`](docs/diseno/README.md).

## Estado

| Fase | Contenido | Estado |
|---|---|---|
| 1 · Base | Usuario con rol, permisos por rol, menú responsive, ingreso y contraseñas | Lista |
| 2 · Catálogos | Productos, Empleados, Clientes, Usuarios y buscadores con autocompletar | Pendiente |
| 3 · Despachos | Despachos y En reparto | Pendiente |
| 4 · Calendario | Calendario de pedidos con festivos | Pendiente |
| 5 · Entregas | Cierre de cuentas, devoluciones, créditos y comisión | Pendiente |
| 6 · Resumen | KPIs del negocio | Pendiente |
| 7 · Finanzas | Compras, Nómina y Gastos | Pendiente |
| 8 · Despliegue | Docker en el NAS Synology, HTTPS detrás del proxy y límite de intentos de ingreso | Pendiente |

Las secciones que aún no existen muestran una página de "todavía no está lista".

## Stack

Django 5.2 (LTS) · PostgreSQL 17 · plantillas Django con HTMX y Alpine.js (archivos en
`static/vendor/`, sin npm) · Docker.

## Desarrollo

Requisitos: Docker con Docker Compose.

```bash
cp .env.example .env          # y llena DJANGO_SECRET_KEY y POSTGRES_PASSWORD
docker compose up -d          # app en http://localhost:8000
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser   # queda con rol Super admin
```

`docker-compose.yml` es solo para desarrollo y siempre corre con `DEBUG=True`. Una clave secreta se genera con:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Los datos de PostgreSQL viven en el volumen de Docker `pgdata`, nunca dentro del repo.

### Tests

```bash
docker compose exec web python manage.py test
```

## Usuarios y roles

Cada usuario entra con su **correo** y tiene un solo rol: Super admin, Admin, Gestión o Info.
La matriz de permisos está en un solo lugar, `core/permisos.py` (copiada de
`docs/diseno/docs/03-roles-y-permisos.md`). De ahí salen el menú de cada rol y el bloqueo en el
servidor: entrar por URL a una vista ajena devuelve 403 "Sin permiso".

No hay envío de correos. Para que un usuario cree su contraseña (o la recupere), el Super admin
genera un **enlace de un solo uso** y se lo manda (por ejemplo, por WhatsApp). El enlace vence en
3 días y deja de servir apenas se usa. La pantalla para generarlo llega con la vista Usuarios
(Fase 2); mientras tanto se puede generar desde la consola con
`usuarios.enlaces.enlace_crear_contrasena`.

## Estructura

```
config/      settings y urls
core/        permisos por rol, Auditable (creado_por/actualizado_por), festivos, formato COP, íconos
usuarios/    modelo Usuario (correo + rol), ingreso y enlace para crear contraseña
templates/   base.html (sidebar / rail / barra móvil), páginas de cuenta y 403
static/      tokens.css (del paquete de diseño), app.css, logos y librerías JS
docs/diseno/ paquete de diseño aprobado
```

## Decisiones pendientes

Marcadas en el código con `TODO(decidir)`; la lista completa está en
`docs/diseno/docs/07-pendientes-y-preguntas.md`.
