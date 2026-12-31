# elbuensabor

App web interna de **Arepas El Buen Sabor del Tolima**: despachos a los vendedores, reparto,
calendario de pedidos, cierre de cuentas (entregas), catálogos y resumen del negocio.

Cómo funciona el negocio está en [Reglas de negocio y cálculos](#reglas-de-negocio-y-cálculos).

## Estado

| Fase | Contenido | Estado |
|---|---|---|
| 1 · Base | Usuario con rol, permisos por rol, menú responsive, ingreso y contraseñas | Lista |
| 2 · Catálogos | Productos, Empleados, Clientes, Usuarios y buscadores con autocompletar | Lista |
| 3 · Despachos | Despachos y En reparto | Lista |
| 4 · Calendario | Calendario de pedidos con festivos | Lista |
| 5 · Entregas | Cierre de cuentas, devoluciones, créditos y comisión | Lista |
| 6 · Resumen | KPIs del negocio | Lista |
| 7 · Finanzas | Compras, Nómina, Gastos y Proveedores | Lista |
| — · Movimientos de caja | Aportes, retiros, inversiones, ahorros y préstamos con cuotas | Lista |
| — · Ventas y Reportes | Venta genérica de contado y reportes descargables | Lista |
| — · Ayuda | Guías paso a paso con capturas, según el rol | Lista |
| 8 · Despliegue | Docker en el NAS Synology, HTTPS detrás del proxy y límite de intentos de ingreso | Lista |

Las secciones que aún no existen muestran una página de "todavía no está lista".

## Stack

Django 5.2 (LTS) · PostgreSQL 17 · plantillas Django con HTMX y Alpine.js (archivos en
`static/vendor/`, sin npm) · django-simple-history (historial de despachos) · openpyxl (reportes en Excel) · Docker.

## Desarrollo

Requisitos: Docker con Docker Compose.

```bash
cp .env.example .env          # y llena DJANGO_SECRET_KEY y POSTGRES_PASSWORD
docker compose up -d          # app en http://localhost:8000
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser   # pide número de documento; queda con rol Super admin
```

`docker-compose.yml` es solo para desarrollo y siempre corre con `DEBUG=True` (para producción, ver
[Despliegue en Portainer](#despliegue-en-portainer)). Una clave secreta se genera con:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Los datos de PostgreSQL viven en el volumen de Docker `pgdata`, nunca dentro del repo.

### Datos de ejemplo

```bash
docker compose exec web python manage.py seed_demo --clave 'una-clave-local'
```

Carga los productos, empleados, clientes, usuarios, despachos, pedidos y cuentas por recibir del
mockup (con nombres inventados), incluida la cuenta del [ejemplo B](#cierre-de-la-cuenta). Entra con el
documento `10000001` (Will, Super admin) o `10000002` (usuario x, Gestión) y la clave que pusiste. Sin
`--clave`, los usuarios quedan sin contraseña. Es solo para desarrollo.

### Tests

```bash
docker compose exec web python manage.py test
```

## Despliegue en Portainer

Producción usa `docker-compose.portainer.yml`: Gunicorn en el puerto **8131** del NAS, PostgreSQL y
un contenedor de respaldos, detrás de Nginx Proxy Manager. En esta guía, `elbuensabor.ejemplo.com`
representa tu dominio y `192.168.1.10` la IP del NAS en la red local. Cámbialos por los tuyos.

### 1. Crear el stack desde el repositorio

1. Crea en el NAS la carpeta de los respaldos: la subcarpeta `elbuensabor` dentro de la carpeta
   compartida `backups`.
2. En Portainer, entra a **Stacks > Add stack**, ponle de nombre `elbuensabor` y elige **Repository**.
3. Completa:
   - **Repository URL:** `https://github.com/watuesta/elbuensabor`
   - **Repository reference:** `refs/heads/main`
   - **Compose path:** `docker-compose.portainer.yml`
4. En **Environment variables**, agrega:

   | Variable | Valor |
   |---|---|
   | `DJANGO_SECRET_KEY` | Una clave larga y aleatoria, distinta a la de desarrollo |
   | `DJANGO_ALLOWED_HOSTS` | `elbuensabor.ejemplo.com` |
   | `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://elbuensabor.ejemplo.com` |
   | `POSTGRES_DB` | `elbuensabor`, opcional |
   | `POSTGRES_USER` | `elbuensabor`, opcional |
   | `POSTGRES_PASSWORD` | Una contraseña larga y aleatoria |
   | `BACKUP_DIR` | `/volume1/backups/elbuensabor` (la carpeta del paso 1) |
   | `BACKUP_RETENCION_DIAS` | `30`, opcional |

5. Pulsa **Deploy the stack**. Se levantan `web` (la app, que aplica las migraciones al arrancar),
   `db` (sin puerto publicado, con los datos en el volumen `elbuensabor_pgdata`) y `backup`.

Guarda `DJANGO_SECRET_KEY` y `POSTGRES_PASSWORD` en tu gestor de contraseñas. Cambiar
`POSTGRES_PASSWORD` después del primer despliegue no cambia la de la base: queda fijada al crear el volumen.

### 2. Publicar el dominio en Nginx Proxy Manager

1. Crea un **Proxy Host** para `elbuensabor.ejemplo.com`.
2. Destino: esquema `http`, IP `192.168.1.10`, puerto `8131`.
3. En la pestaña **SSL**, pide un certificado de Let's Encrypt y activa **Force SSL**.

Entra siempre por `https://`. Las cookies solo viajan por HTTPS, así que el ingreso no funciona
entrando directo a `http://192.168.1.10:8131`.

### 3. Crear el primer usuario

En Portainer, abre la **Console** del contenedor `elbuensabor-web-1` y ejecuta
`python manage.py createsuperuser` (pide número de documento; queda con rol Super admin). Los demás
usuarios se crean desde la vista Usuarios. No cargues los datos de ejemplo en producción.

### Actualizar

1. Fusiona el cambio en `main`.
2. Si toca modelos o migraciones, haz antes un respaldo: reinicia `elbuensabor-backup-1` y revisa en
   sus logs que diga `Respaldo creado`.
3. En **Stacks > elbuensabor**, pulsa **Pull and redeploy**.

Los datos se conservan entre despliegues. No borres el volumen de la base.

### Respaldos

El contenedor `backup` ejecuta `pg_dump` al arrancar y luego cada 24 horas (la hora depende de cuándo
arrancó). Guarda archivos como `elbuensabor-2026-12-27_0300.dump` en `BACKUP_DIR` y borra los que
tengan más de `BACKUP_RETENCION_DIAS` días, solo después de crear uno nuevo.

- **Revisar que funciona:** los logs de `elbuensabor-backup-1` muestran `Respaldo creado: ...` o
  `ERROR: no se pudo crear el respaldo` (en ese caso reintenta cada hora).
- **Copia fuera del NAS:** incluye la carpeta `backups` en Hyper Backup. Los respaldos tienen datos
  personales: no los subas al repositorio ni los compartas.

**Restaurar** reemplaza los datos actuales por los del archivo:

1. Detén `elbuensabor-web-1`.
2. Abre la **Console** de `elbuensabor-backup-1` con `/bin/sh`, mira los archivos con
   `ls -l /respaldos` y restaura el que elijas:

   ```sh
   dropdb --force "$PGDATABASE" && createdb "$PGDATABASE"
   pg_restore --exit-on-error --no-owner -d "$PGDATABASE" /respaldos/elbuensabor-2026-12-27_0300.dump
   ```

   La base se borra y se crea de nuevo para que no queden tablas de una versión posterior. Antes de
   borrarla, confirma que el archivo existe y se puede leer con `pg_restore --list <archivo>`.

3. Vuelve a iniciar `elbuensabor-web-1` y revisa la app. Si restauras porque una actualización salió
   mal, revierte antes el cambio en `main` y usa **Pull and redeploy** en vez de iniciar el
   contenedor, o las migraciones nuevas se vuelven a aplicar.

Prueba una restauración al menos una vez.

## En el celular

La app se puede dejar como acceso directo: en iPhone, **Compartir > Agregar a pantalla de inicio**; en Android,
**menú > Agregar a pantalla principal**. Usa el chef como ícono (`templates/componentes/iconos_app.html`). Si
el acceso se creó antes de un cambio de ícono, hay que borrarlo y agregarlo de nuevo.

El doble toque y tocar un campo no agrandan la pantalla (en pantallas táctiles los campos usan letra de 16px o
más). El zoom con dos dedos sigue disponible.

## Menú

- Sidebar en escritorio, rail de íconos con su nombre debajo en tablet y cajón en móvil (`templates/base.html`).
- **Operación, Gestión y Finanzas se pliegan** con su título para ahorrar espacio (`GRUPOS_PLEGABLES`
  en `core/permisos.py`). Plegado muestra cuántas vistas guarda y un punto si ahí está la página
  actual. El navegador recuerda lo plegado, y el grupo de la página actual siempre abre.
- En el rail de tablet no hay títulos: los grupos se ven completos.
- **Barra superior**, fija en todas las vistas con sesión: a la izquierda la ruta (casita que lleva
  al inicio del rol › grupo › vista, y el registro en las páginas de detalle) y a la derecha el
  usuario, con sus iniciales (las de las dos primeras palabras del nombre, sin contar guiones ni paréntesis: William Atuesta → WA),
  nombre y rol. Su desplegable tiene **[Ayuda](#ayuda)** y **Cerrar sesión**, y abre aunque el JavaScript no cargue. En el celular la barra muestra el botón del
  menú, el título de la vista y las iniciales.

## Ayuda

Guías de uso paso a paso, en el menú del usuario › **Ayuda** (`/ayuda/`).

- **Índice:** «Primeros pasos» y una tarjeta por módulo del rol. Cada guía tiene su propio índice de tareas, con
  capturas y, en seis de ellas, una animación (WebP) que solo arranca al tocar «Ver animación».
- **Buscador** (en el índice y en cada guía, `ayuda/buscador.py`): busca mientras se escribe en títulos, pasos y
  notas, y cada resultado abre la guía en su tarea. No importan tildes, mayúsculas ni terminaciones, y entiende
  sinónimos («fiado» → crédito, «clave» → contraseña), que se agregan en `SINONIMOS`.
  Si nada tiene todas las palabras, muestra lo más parecido. Solo encuentra lo que el rol puede ver.
- **Según el rol:** la guía de un módulo exige poder verlo (sin permiso, 403) y cada tarea o paso puede exigir su
  acción de `core/permisos.py`: Gestión no ve cómo editar un producto, y solo el Super admin ve cómo reabrir una entrega. Info ve
  capturas tomadas con su rol.
- **El contenido** está en `ayuda/guias.py`. Al cambiar una regla, un botón o una pantalla, se actualiza ahí; un
  test avisa si un módulo del menú se queda sin guía o si falta o sobra una imagen.
- **Las capturas** (`static/ayuda/`) tienen solo datos inventados y se vuelven a tomar con
  `herramientas/ayuda/capturar.py`, sin tocar la base de desarrollo ([instrucciones](herramientas/ayuda/LEEME.md)).
  Son archivos estáticos: no llevan permiso, así que nunca deben mostrar datos reales.

## Vistas en vivo

- **Resumen del negocio** se refresca solo cada 60 s (no al consultar un mes anterior).
- **En reparto** y **Calendario de pedidos** se refrescan solos cada **30 s** y al volver a la
  pestaña (útil en la pantalla de la fábrica). Se espera mientras haya un popup abierto, se esté
  escribiendo en un campo o la pestaña esté oculta (`puedeRefrescar` en `static/js/app.js`).
- En el **Calendario de pedidos**, los filtros, el mes, las pestañas y las páginas cambian solo el
  contenido, sin recargar la página ni perder la posición (`componentes/sin_recargar.html`).
- **Entregas** no se recarga sola, para no borrar lo que se está escribiendo: cada 30 s compara una
  huella de los datos (`/entregas/version/`, `operacion/entregas.py::version`) y, si algo cambió en
  otro equipo, muestra «Hay cambios nuevos · Actualizar».
- Las cuatro muestran el indicador **«En vivo»** (punto verde) con la hora de la última
  actualización o revisión (`componentes/en_vivo.html`), también en móvil.

## Mensajes y confirmaciones

- La app no usa los diálogos del navegador (`confirm`, `alert`, `prompt`). Lo que no tiene vuelta
  atrás (recibir una cuenta, cancelar un pedido, eliminar un registro, desactivar un usuario) pide
  confirmación, igual que cerrar sesión, en un popup con la marca (`componentes/confirmacion.html`): basta con poner `data-confirmar`,
  `data-confirmar-titulo` y `data-confirmar-boton` en el formulario. El foco arranca en «Volver»;
  Esc o clic fuera no hacen nada.
- Los campos obligatorios o con formato inválido no muestran el globo del navegador: el campo se
  marca en rojo con el mensaje debajo, igual que los errores del servidor.
- Si una acción falla (sin permiso, error del servidor o sin conexión), sale un aviso en rojo; con la
  sesión vencida, la página se recarga y lleva a ingresar (`static/js/app.js`).

## Reglas de negocio y cálculos

Fuente de verdad de cómo se mueve la plata. Los cálculos viven en `operacion/calculos.py` y los permisos
en `core/permisos.py`; si cambia una regla, se cambia allí, en sus tests y aquí.

### Flujo del día

```
Calendario (pedido Activo) ── «Asignar al repartidor» ──┐
                                                        ▼
Despachos (productos del repartidor) ── «Despachar» ──► En reparto ──► Entregas (cerrar la cuenta del día)
                                                                        · devoluciones
                                                                        · ventas a crédito
                                                                        · ganancia del repartidor
                                                                        · dinero recibido
```

Por fuera de ese flujo están las **Ventas** genéricas de contado.

| Qué | Estados |
|---|---|
| Pedido | Activo → Asignado (en el código, `ENTREGADO`) o Cancelado. Cancelado no tiene vuelta atrás |
| Despacho (un repartidor y un día) | Por despachar → En reparto |
| Cuenta del día (se crea al despachar) | Pendiente → En proceso → Recibida. Solo el Super admin la reabre |

### Productos y precios

- El tipo decide la unidad: **Masa** se vende en `KG` y **Arepas** en `PAQUETE`.
- Valor de una línea = cantidad × precio unitario. El precio se **guarda en la línea** al registrarla:
  cambiar el costo de un producto no altera lo ya despachado.
- Dinero en pesos colombianos sin decimales, redondeando al peso más cercano (la mitad sube).
  Se calcula en el servidor; la pantalla solo muestra vistas previas.

### Cierre de la cuenta

```
vendido             = entregado − devuelto
comisión            = vendido × porcentaje del repartidor
cobrado             = vendido − créditos a clientes
ganancia pagada hoy = mín(comisión, cobrado), nunca menos de 0
dinero a recibir    = cobrado − ganancia pagada hoy + créditos anteriores que traiga cobrados
                      − entregas parciales ya registradas
```

- La comisión incluye lo vendido a crédito: la venta se hizo aunque esté por cobrar.
- Lo que no se le alcance a pagar de la comisión queda acumulado; el negocio no le entrega dinero ese día.
- Los créditos anteriores se suman solo por su valor, sin comisión (ya se causó el día de la venta).
- Una **entrega parcial** solo adelanta dinero: no cambia la comisión ni el libro de ganancias, que se
  registran al recibir la cuenta.
- El porcentaje es de cada repartidor. Al cambiarlo, las cuentas sin recibir (también las de días
  anteriores) se liquidan con el nuevo. Las recibidas, las reabiertas y las ventas conservan el que se
  les aplicó.

**Ejemplo A.** Carlos vendió $127.000, un cliente quedó debiendo $9.000 y su porcentaje es 20 %.
Comisión $25.400; cobró $118.000; entrega **$92.600**.

**Ejemplo B.** A Juan Carlos se le entregaron 40 paquetes de arepa a $2.000 y 6 kg de masa a $1.800;
devolvió 5 paquetes. Vendido = $80.000 + $10.800 − $10.000 = **$80.800**. Un cliente quedó debiendo
10 paquetes ($20.000). Comisión 20 % = $16.160. Entrega $80.800 − $20.000 − $16.160 = **$44.640**.

### Cifras del Resumen

| Cifra | Cómo se calcula |
|---|---|
| Despachado | Total de los despachos en reparto del periodo |
| Recibido | Dinero de las entregas recibidas en el periodo (las reabiertas no cuentan) + entregas parciales del periodo (sin las anuladas) + ventas genéricas |
| Por recibir | Total entregado de las cuentas sin recibir, de cualquier fecha, menos lo ya entregado en parciales |
| Créditos por cobrar | Créditos sin pagar, de cualquier fecha |
| Ganancia vendedores | Comisión causada en el periodo (cuentas y ventas) − reversada; aparte, lo pagado y lo por pagar |
| Ventas | Vendido (entregado − devuelto) por fecha de despacho + ventas genéricas activas |
| Devoluciones | Valor devuelto / valor entregado en despachos |
| Nómina | Pagos del periodo − anticipos descontados (los abonos a préstamos no la bajan) |
| Utilidad estimada | Ventas − ganancia vendedores − compras − nómina − gastos + rendimientos − pérdidas + intereses cobrados − intereses pagados + pérdidas recuperadas |

En «En números» la comisión de una cuenta sin recibir se estima con el porcentaje actual del repartidor (las reabiertas conservan el suyo).
La semana empieza el lunes y ningún periodo pasa de hoy. Un mes anterior va del día 1 al último.

### Movimientos de caja

Plata que entra o sale y **no** es venta, compra, nómina ni gasto. **El capital nunca es ingreso ni gasto.**

| Tipo | Dinero | Afecta la ganancia |
|---|---|---|
| Aporte y retiro del dueño | Entra / sale | No |
| Inversión | Sale y vuelve | Solo el rendimiento y la pérdida |
| Ahorro | Se guarda en un bolsillo y se puede sacar | No |
| Préstamo recibido | Entra y se paga | Solo el interés pagado (resta) |
| Préstamo otorgado (empleado o tercero) | Sale y vuelve | Interés cobrado (suma) y pérdida si no vuelve |

- **Inversión:** cada devolución recupera primero el capital; el excedente es rendimiento, en la fecha en
  que se recibe. Ejemplo: salen $5.000.000 y vuelven $5.050.000: rendimiento $50.000. Se cierran a mano.
- **Ahorro:** es un bolsillo. Se le **agrega** plata y se le **saca**; el total es el valor inicial más lo agregado
  menos lo sacado, y ningún día puede quedar en negativo (tampoco al corregir o eliminar un registro). No tiene
  estado, no se cierra, no rinde ni genera pérdida. Si llega a dar intereses, se registran como aporte del dueño.
- **Cerrar:** el capital que no volvió es **pérdida en la fecha del cierre** (con motivo). Lo que llegue después es
  «pérdida recuperada» en la fecha en que llega; el mes del cierre no cambia. «Deshacer cierre» corrige un error y
  no se puede si ya hay pagos posteriores.
- **Préstamos:** cada abono separa capital e interés. Con plazo, el **interés es un % mensual sobre lo prestado**,
  igual todos los meses: $1.200.000 a 6 meses al 7 % son 6 cuotas de **$284.000** ($200.000 de capital y
  $84.000 de interés). La última cuota ajusta los pesos del redondeo.
  - La primera cuota vence un mes después (se puede cambiar) y las demás el mismo día, o el último del mes.
  - Los abonos cubren las cuotas en orden. Si se devuelve todo el capital antes, no se cobra el interés de los
    meses que aún no habían empezado. No hay interés de mora.
  - El interés cuenta cuando se paga, no cuando vence.
  - Se cierra solo al devolver el capital y pagar el interés de los meses empezados.
  - Un préstamo recibido no se puede cerrar mientras el negocio deba.
- **Nómina:** si el empleado tiene un préstamo, en el pago se escribe cuánto abona (vacío: nada). Primero se
  descuenta el anticipo. La nómina **sigue valiendo lo mismo** (salario $160.000 con abono de $40.000: recibe
  $120.000, la nómina cuenta $160.000 y el préstamo baja $40.000). Ese abono solo se cambia desde Nómina.
  A los repartidores se les registra el abono a mano en el préstamo.

### Permisos por rol

Cada usuario tiene un solo rol. Entrar por URL a algo sin permiso devuelve 403: se valida en el servidor,
no solo ocultando enlaces. Cada rol inicia en: Super admin y Admin en el Resumen, Gestión en Despachos
e Info en el Calendario.

«Todo» son todas las acciones de esa fila; «—», ninguna.

| Vista | Super admin | Admin | Gestión | Info |
|---|---|---|---|---|
| Resumen del negocio | Todo | Todo | — | — |
| Reportes | Todo | Todo | Ver | — |
| Despachos | Todo | Todo | Todo | — |
| En reparto | Todo | Todo | Todo | Todo |
| Calendario de pedidos | Todo | Todo | Ver, crear, editar, asignar al repartidor, cancelar, ver valores | Ver, crear |
| Entregas | Todo | Ver, recibir cuentas, pagar ganancia, anular parciales | Ver, recibir cuentas, pagar ganancia, anular parciales | — |
| Ventas | Todo | Todo | Todo | — |
| Créditos de clientes | Todo | Todo | Todo | Crear |
| Productos | Todo | Todo | Ver, usar en buscadores, crear | Usar en buscadores |
| Empleados | Todo | Todo | Ver, usar en buscadores, crear, editar | Usar en buscadores |
| Clientes | Todo | Todo | Ver, usar en buscadores, crear, crear desde el buscador, editar | Usar en buscadores, crear desde el buscador |
| Compras | Todo | Todo | — | — |
| Nómina | Todo | Todo | — | — |
| Gastos | Todo | Todo | — | — |
| Proveedores | Todo | Todo | — | — |
| Movimientos de caja | Todo | Todo | — | — |
| Usuarios | Todo | Ver | — | — |

- En reparto, el botón «Ver detalle» (muestra el porcentaje y lo que se le paga al repartidor) exige
  poder ver Despachos.
- El porcentaje de un empleado lo escribe quien lo registra; después solo lo cambian Admin y Super admin.

### Reglas de interfaz que no se negocian

- Todo campo para elegir empleado, producto o cliente es un **combobox con búsqueda y autocompletar**,
  nunca un `<select>` largo ni un texto libre. El de cliente permite crearlo al vuelo.
- Agregar registros es rápido: Enter para agregar, el foco vuelve al buscador, chips de frecuentes y
  stepper de cantidad.
- Todo lo que se crea o edita guarda quién y cuándo, y la interfaz lo muestra («Registrado por Will · Super admin»).
- Responsive: escritorio (≥1200, menú lateral), tablet (768–1199, riel de íconos con su nombre) y móvil (<768, barra
  superior y menú en cajón) son la misma plantilla adaptada. Objetivos táctiles de 44 px o más en móvil.
- Los estados nunca se distinguen solo por color: siempre llevan texto.
- Colores y tipografía (Montserrat) salen de las variables de `static/css/tokens.css`.
- Interfaz y mensajes en español de Colombia, formato `$127.000` y zona horaria `America/Bogota`.
- Los campos en pesos (`.campo__grupo--dinero`) muestran el punto de miles mientras se escribe (`static/js/app.js`).
  Es solo la vista: se guarda el número.

## Usuarios y roles

Cada usuario entra con su **número de documento** (solo números; se aceptan puntos o espacios al
escribirlo) y su contraseña, y tiene un solo rol: Super admin, Admin, Gestión o Info. El correo es
un dato de contacto opcional y no sirve para entrar. Los usuarios creados antes de este cambio
quedan con un documento provisional (su id con 5 dígitos, p. ej. `00001`): el Super admin lo
cambia por el real en **Usuarios**.
La [matriz de permisos](#permisos-por-rol) está en un solo lugar, `core/permisos.py`. De ahí salen el
menú de cada rol y el bloqueo en el servidor.

No hay envío de correos. Al crear un usuario en **Usuarios**, el Super admin ve un **enlace de un
solo uso** para copiar y mandárselo (por ejemplo, por WhatsApp). Si alguien olvida la contraseña,
el Super admin le genera un enlace nuevo con el botón de enlace de su fila. El enlace vence en
3 días y deja de servir apenas se usa.

**Contraseña:** mínimo 8 caracteres; no puede ser solo números, ni estar entre las contraseñas comunes, ni
parecerse al nombre, al documento o al correo del usuario. No se exigen mayúsculas ni símbolos y no vence.
Se revisa al crearla o cambiarla: las que ya existen siguen funcionando.

**Límite de intentos:** 5 contraseñas equivocadas seguidas (en menos de 15 minutos) bloquean ese
número de documento durante 15 minutos, también en `/admin/`; mientras tanto no entra ni con la
contraseña correcta. El Super admin puede desbloquearlo antes en **Usuarios** (botón del candado), y
crear la contraseña con un enlace nuevo también lo desbloquea. Se cuenta por documento y no por IP.

Si el bloqueado es el único Super admin, puede esperar o desbloquearse desde la **Console** del
contenedor `web` (cambiando el número de documento):

```sh
python manage.py shell -c "from usuarios import intentos; intentos.limpiar('1234567890')"
```

Quien conozca un documento puede bloquearlo a propósito. Si eso llega a pasar, restringe quién llega
al dominio con una **Access List** en Nginx Proxy Manager.

## Códigos

Cada registro tiene un código para buscarlo, imprimirlo o nombrarlo («revísame el GA-1042»). Empiezan en 1001:

| Módulo | Código | Módulo | Código |
|---|---|---|---|
| Productos | `PR-1001` | Compras | `CO-1001` |
| Empleados | `EM-1001` | Nómina | `NO-1001` |
| Clientes | `CL-1001` | Gastos | `GA-1001` |
| Usuarios | `US-1001` | Pedidos | `PE-1001` |
| Proveedores | `PV-1001` | Ventas | `VE-1001` |
| Movimientos de caja | `MC-1001` | | |

- Se calcula (`1000 + id`, en `core/codigos.py`); no es la llave ni se guarda. Cambiar un prefijo no toca datos.
- **Varias personas al tiempo:** el `id` lo entrega una secuencia de PostgreSQL, así que nunca se repite.
  Puede saltarse números; no sirve como consecutivo oficial (DIAN), que iría en un campo aparte.
- Los buscadores aceptan el código («GA-1042», «ga 1042» o «ga1042»). En Finanzas lo encuentran en cualquier mes.
- Los pedidos y las ventas no tienen buscador de texto: su código se ve en la lista, el detalle y los reportes.

## Avisos

El resultado de cada acción sale como una **tira a la derecha** (arriba, en celular): verde si salió
bien, azul si informa, naranja si advierte y roja si hubo un error. Se van solas (5 s; las
advertencias 8 s) menos los **errores**, que se quedan hasta cerrarlos. Salen de `messages` de Django
(`templates/componentes/tiras.html` + `window.avisar` en `static/js/app.js`); sin JavaScript se ven
arriba de la página. Las notas fijas y los errores de formulario siguen dentro de la página.

## Catálogos

- **Crear y editar en popup** en Productos, Empleados, Clientes, Usuarios, Compras, Nómina, Gastos y
  Proveedores (`core/catalogo.py` + `templates/componentes/catalogo_popup.html`; los campos de cada vista
  están en su `*_form.html`). Con errores, el popup sigue abierto con lo escrito. Con cambios sin guardar,
  Esc o un clic fuera no lo cierran. Sin JavaScript, la misma ficha se abre como página.
- **Dirección del cliente:** por campos (tipo de vía, número, cruce y placa —cada uno con **Sur /
  Este** opcional—, local/piso/apartamento, barrio o vereda, municipio —viene «Ibagué»—, indicaciones y
  enlace opcional de Google Maps) o **«Sin nomenclatura»** (exige barrio o indicaciones). Es opcional.
  El popup muestra cómo queda y **«Probar en el mapa»** abre Google Maps sin API key: el enlace pegado
  o, si no hay, una búsqueda con vía, barrio, municipio, Tolima y Colombia («Sin nomenclatura» sin
  barrio ni enlace no tiene mapa, para no mandar al centro de la ciudad). Al crear el cliente desde
  el buscador **al programar un pedido** se puede «Agregar dirección» (crédito y venta no la piden). Reglas en `personas/direcciones.py` y `Cliente` (la vista previa de
  `static/js/app.js` las repite).
- **Productos:** los crean Super admin, Admin y Gestión; editarlos (incluido el costo) y eliminarlos es de
  Admin y Super admin.
- **Eliminar es un borrado lógico:** el registro deja de aparecer en listas y buscadores, pero lo
  ya registrado (despachos, cuentas) no cambia.
- **Buscadores:** todo campo para elegir empleado, producto o cliente es un combobox con
  autocompletar (`templates/componentes/combobox.html` + `static/js/combobox.js`). Busca sin
  importar tildes ni mayúsculas (extensión `unaccent` de PostgreSQL) en
  `/buscar/productos/`, `/buscar/empleados/` y `/buscar/clientes/`.
  En Compras, Nómina y Gastos el buscador de la lista sugiere solo lo que hay en pantalla (el mes elegido o
  lo que está por pagar): proveedores y detalles, empleados, o gastos (`?sugerencias=1`, `finanzas/views.py`).
  Con algo escrito, la flecha se cambia por una **x** que borra el campo de un toque. Si la lista está
  filtrada por ese buscador, la x además quita el filtro (los demás se conservan). En Despachos solo borra
  el nombre: el despacho sigue en pantalla hasta elegir otro empleado, y si se sale del campo sin elegir,
  el nombre vuelve.
- **Tipo de empleado:** *Repartidor* (sale con despachos, gana comisión y se le paga en Entregas)
  o *Producción* (trabaja en la fábrica y se le paga por Nómina). Despachos, pedidos y Entregas
  solo buscan repartidores.
- **Apodo del empleado (opcional):** p. ej. «Memín». Todo buscador de empleado encuentra por
  nombre o por apodo en la misma caja («memin», «memín rodríguez»). El apodo se ve como una
  pastilla junto al nombre (`templates/componentes/apodo.html`) en Empleados, Despachos, En reparto,
  Entregas, Calendario, Ventas, Nómina y Resumen, y dentro del buscador mientras esté elegido;
  en popups, alertas y reportes sale como
  «Carlos Rodríguez (Memín)».
- **Porcentaje de ganancia:** cada repartidor tiene el suyo y se escribe al crearlo (quien lo
  registre, incluida Gestión). Después solo lo cambian Admin y Super admin. Producción queda en 0.
- **Auditoría:** cada registro guarda quién lo creó y quién lo editó por última vez.

## Despachos y En reparto

- **Despachos:** se elige el empleado y se agregan productos (Enter para agregar; el foco vuelve
  al buscador; chips de frecuentes; stepper de cantidad). Hay un despacho por empleado y día, y la
  fecha es la de hoy salvo que se elija otra arriba. **Despachar** lo pasa a En reparto: la vista
  queda limpia para el siguiente despacho y un mensaje confirma que se creó y que se ve en
  «En reparto».
- **Precio guardado en la línea:** cada ítem guarda el costo del producto al registrarlo, así que
  cambiar un costo no altera lo ya despachado.
- **Después de despachar** se cambia con el popup «Editar despacho» (productos, cantidades,
  empleado y fecha). El motivo del cambio queda en el historial (`django-simple-history`), junto con
  quién lo hizo.
- **A pagar** se calcula en el servidor con `operacion/calculos.py::comision`, la única función que
  decide la comisión.
- **En reparto** muestra lo que cada empleado tiene en la calle, sin el porcentaje de comisión.
  Se navega por días como Entregas (‹ fecha › Hoy) y conserva el filtro de empleado.
  Arriba muestra los pedidos despachados (uno por repartidor y día), cuántos ya entregaron cuentas,
  cuántos faltan por recibir (incluye las entregas parciales y reabiertas) y el total despachado en pesos.
  Las tarjetas con las cuentas ya entregadas van en verde (como su indicador) y salen primero; dentro de cada grupo, por nombre.
- **Cuentas entregadas:** cuando la cuenta del día se recibe en Entregas, el despacho muestra
  «Cuentas entregadas» (en En reparto, en Despachos y en el detalle) y ya no ofrece «Editar
  despacho»; el servidor también lo rechaza. Para venderle algo más a ese repartidor se usa **Ventas**.
- **Exportar** abre el reporte de Despachos del día (verlo, descargarlo en CSV o imprimirlo).
- **Créditos antes de la entrega:** cada despacho en reparto tiene **«Agregar crédito»**. Abre un
  popup con el buscador de clientes (y «+ Crear cliente» si no existe) y **qué quedó debiendo**:
  - **Todo el despacho:** todo lo que queda disponible de cada producto.
  - **Algunos productos** (la opción por defecto): la cantidad de cada producto, con «Todo» por fila.
  - **Otro valor:** un monto específico, como antes.

  El valor de los productos sale de los precios guardados en el despacho. Disponible = despachado −
  devuelto − lo que ya está en otros créditos; lo que queda en crédito ya se vendió, así que no se
  puede devolver en Entregas ni bajar o quitar del despacho. La fecha es la del despacho y el
  crédito es el mismo del paso 2 de Entregas, que usa este mismo popup para agregar y editar.
  Los créditos del día no pueden superar lo despachado.
  - **Quién:** cualquier rol lo registra (Info incluido). Editarlo, quitarlo y marcarlo cobrado
    solo lo hacen Gestión, Admin y Super admin, y solo mientras la cuenta no esté recibida.
  - **Ya cobrado por el negocio:** si el admin le cobró al cliente antes de la entrega, se marca
    en el mismo popup («El negocio ya lo cobró») o después con **«Marcar cobrado»** (En reparto) o
    **«Registrar pago»** (Entregas), con su medio
    de pago (efectivo o transferencia). El vendedor no entrega ese valor y su ganancia no cambia; en
    Entregas el crédito sale como «cobrado por el negocio… antes de la entrega» y el cierre lo aclara.
  - **Un crédito cobrado no se edita ni se quita.** Si se marcó por error, **«Deshacer cobro»**
    (Gestión, Admin y Super admin) lo devuelve a pendiente mientras la cuenta no esté recibida.

## Calendario de pedidos

- **Calendario mensual** con los pedidos activos y asignados (los cancelados no se ven) y los
  **festivos de Colombia automáticos** (librería `holidays`, con Ley Emiliani).
- **Casillas de tamaño fijo:** cada día muestra hasta 3 filas (el festivo ocupa una). Si hay más
  pedidos, se ven los primeros y un botón **«+N más»** que abre todos los pedidos del día, con
  «Programar otro este día». En móvil, los puntos (máximo 3 y «+N») abren el mismo listado.
- **Programar pedido:** producto, cantidad, fecha y hora de entrega, cliente y repartidor. El
  **repartidor es opcional**: si aún no se sabe, el pedido queda «Sin repartidor» y se asigna después. Si el
  cliente no existe se crea desde el mismo buscador («+ Crear cliente «…»»), con nombre, apellido,
  teléfono y negocio (estos dos opcionales).
- **Doble clic en un día** (de hoy en adelante) abre «Programar pedido» con esa fecha. Los días
  pasados no, porque no se programan pedidos en el pasado; los chips de pedido siguen abriendo su detalle.
- **Pedidos programados:** abre en **Activos**, de a **10 por página**, lo más reciente arriba. **Todos** (al final) son los activos
  y asignados; los cancelados solo salen en su filtro **Cancelados**; la página conserva el mes,
  el estado y los filtros de empleado y cliente (`core/paginacion.py`, el mismo componente de Reportes).
- **Asignar al repartidor:** pasa el pedido de ACTIVO a ASIGNADO y lo suma a las cuentas de **hoy**
  de ese repartidor (un ítem con origen «calendario» en su despacho del día, aunque ya haya salido),
  sea cual sea la fecha de entrega del pedido.
  **Si la cuenta de hoy ya se recibió**, un popup pregunta antes de sumarlo a las cuentas del día
  siguiente (o del primero que no esté recibido); también deja elegir otro repartidor. La fecha de
  entrega del pedido no cambia. Queda en el despacho de ese día: si todavía no había salido, hay
  que **Despachar** para que pase a En reparto, Entregas y Reportes.
  Si no tiene repartidor, no se asigna: un popup lo avisa y **«Elegir repartidor»** abre la edición
  en ese campo; después de guardar se vuelve a presionar «Asignar».
  Un pedido CANCELADO no se asigna a nadie y no tiene vuelta atrás.
- **Asignados:** solo los pedidos que vinieron del calendario y ya se le asignaron al repartidor.
- **Dirección en el calendario:** si el cliente tiene dirección, sale en cada pedido y abre
  Google Maps al tocarla (el enlace pegado del cliente, o una búsqueda). Las indicaciones para llegar
  salen en el detalle del pedido (en el popup de los pedidos de un día sale como texto; el enlace está en el
  detalle). La ven todos los roles que ven el calendario.
- **Rol Info:** ve el calendario y agrega pedidos, sin valores en dinero y sin asignar, editar ni
  cancelar. Puede crear clientes **solo** desde el buscador («+ Crear cliente»), sin la vista Clientes. También ve **En reparto** (con los valores en pesos) pero no el botón «Ver detalle»,
  porque ahí aparece el porcentaje y lo que se le paga a cada repartidor.
- Pendiente: avisar al programar en un festivo (`TODO(decidir)`).

## Entregas

Cierre de la cuenta de cada repartidor por día despachado (`operacion/entregas.py`). Al despachar
se crea su cuenta del día: *Pendiente* → *En proceso* (al registrar algo) → *Recibida*.

- **Navegación:** día por día, tira de 5 días con sus pendientes y alerta cuando alguien lleva
  varios días sin entregar. Debajo, **Cuentas**: buscador de vendedor, una tarjeta por cuenta (vendedor, día,
  despachado y estado) y tres pestañas:
  - *Por recibir hoy* (la de entrada): lo que falta de ese día. Al recibir una cuenta, sale de aquí. Si
    quedan cuentas de otros días, un aviso lo dice y lleva a verlas.
  - *Recibidas hoy*: las cuentas de los despachos de ese día que ya se recibieron.
  - *Pendientes de todos los días*: todo lo que falta por recibir, sin importar el día.

  Al elegir otro día (tira, flechas, calendario), «hoy» cambia por la fecha: «Por recibir del dom 20».
- **Diseño:** en escritorio, los pasos 1 y 2 a la izquierda y «Recibir el dinero» fijo a la derecha;
  en tablet una columna (el cierre en dos columnas dentro de su tarjeta); en móvil todo apilado, las
  tarjetas de cuentas se desplazan de lado y los productos se ven como tarjetas.
- **Estado de cuenta** (botón en la cabecera de la cuenta): popup con lo que tiene por recibir, sus
  créditos por cobrar, su ganancia sin pagar (con «Pagar») y sus días recientes, cada uno con enlace.
- **1 · ¿Devolvió producto?** por producto (nunca más de lo entregado). Se guarda al recibir, al
  agregar un crédito, al «Registrar pago» o «Deshacer cobro», o con
  **«Guardar cambios»** (gris sin cambios; vinotinto cuando los hay). Con cambios sin guardar, la app
  pregunta antes de salir (al recargar o cerrar la pestaña, el aviso es el del navegador). Cada producto muestra quién lo asignó: «calendario» o el
  usuario que lo agregó, como en Despachos.
- **2 · ¿Algún cliente quedó debiendo?** «+ Agregar crédito» y el lápiz abren el **mismo popup de En
  reparto** (todo el despacho, algunos productos u otro valor; cliente con creación al vuelo). Lleva
  las devoluciones escritas en el paso 1 aunque no se hayan guardado: con ellas calcula lo
  disponible, y al guardar se guardan junto con el crédito (todo o nada). Queda a nombre del cliente
  y del vendedor; se marca cobrado, se edita o se quita mientras la cuenta no esté recibida.
- **3 · Recibir el dinero:** desglose paso a paso — total vendido − ventas a crédito = **cobrado
  por el repartidor** − la ganancia que se queda = **debe entregar** — y un recuadro con su
  **ganancia total** (el desglose entre lo que se queda y lo que se le paga después sale solo si lo
  cobrado no alcanza; el acumulado de antes, solo si lo hay). La ganancia se
  **paga siempre en la entrega** (se la queda de lo cobrado; no se elige); el monto **no se escribe**:
  se da por recibido exactamente lo que «Debe entregar» y solo se elige el medio de pago (efectivo,
  transferencia o mixto, que debe sumar ese valor). Si la cuenta cambió mientras se veía, no se recibe
  y avisa el valor nuevo.
  - Ejemplo: $20.000 vendido, $10.000 a crédito, 20% → cobró $10.000, ganancia $4.000 → entrega $6.000.
  - **Si lo cobrado no alcanza** para su ganancia (p. ej. $10.000 vendido, todo a crédito → cobró
    $0, ganancia $2.000), entrega **$0** y lo que falta de su ganancia **se acumula
    solo** para pagárselo después en Entregas. El negocio no le entrega dinero ese día.
- Las fórmulas están en [Cierre de la cuenta](#cierre-de-la-cuenta).
- **Entrega parcial:** si el repartidor trae solo una parte, **«Registrar entrega parcial»** la guarda (valor y
  medio) y la cuenta sigue abierta, marcada «Parcial · falta $X». Se puede seguir corrigiendo devoluciones y
  créditos; lo que falta se recalcula.
  - Siempre es **menor** que lo que falta: para entregar todo se recibe la cuenta.
  - Con varios días pendientes, se escribe un solo valor y **cubre primero el día más viejo**; el popup muestra
    qué días cubre antes de guardar. Un día cubierto no se cierra solo: se revisa y se recibe en $0.
  - Cuenta como **recibido el día que entra**. Al recibir la cuenta solo se recibe lo que falta.
  - La **anulan** Gestión, Admin y Super admin, con motivo, mientras sus días no estén recibidos; queda a la vista.
  - Si después de corregir la cuenta resulta que entregó de más, no deja cerrarla: se anula la parcial o se recibe
    ese día junto con otros pendientes. Si la parcial también cubre un día ya recibido, el Super admin tiene que
    reabrir esa entrega para anularla. Devolverle el excedente o dejárselo a favor está por decidir.
  - Con parciales, el despacho no se pasa a otro repartidor ni a otra fecha. Una entrega reabierta no admite
    parciales nuevas; las que tenía siguen contando.
- **Recibir varios días juntos** con una sola entrega de dinero.
- **Antes de recibir** (un día o varios) sale un popup con lo que se va a recibir y el aviso de que
  después ya no se puede editar (solo el Super admin puede reabrirla).
- **Foto al recibir:** la cuenta guarda sus totales y el porcentaje aplicado; cambiar después el
  porcentaje del empleado no altera lo cerrado. Una cuenta recibida bloquea su despacho.
- **Reabrir una entrega (solo Super admin):** «Reabrir entrega» en una cuenta recibida, con un **comentario
  obligatorio** que queda a la vista con quién, cuándo y lo que se había recibido (`Reapertura`).
  - Mientras está reabierta, nadie más la cambia (devoluciones, créditos, despacho ni cierre) y su dinero y
    su ganancia no cuentan. El formulario llega con lo que se había registrado.
  - Al recibirla otra vez se corrige la **misma** recepción y los mismos movimientos de ganancia: todo sigue
    contando en su **fecha original**. Conserva el porcentaje que ya se había aplicado.
  - Los días recibidos con un solo pago se reabren y se reciben juntos. Los créditos anteriores que trajo
    cobrados vuelven a pendientes y llegan marcados; hasta entonces no se pueden cobrar por otro lado, para no
    contar ese dinero dos veces. En el despacho se cambian productos y cantidades, no el
    repartidor ni la fecha.
  - Si su ganancia ya se había pagado, el saldo puede quedar negativo; se cuadra al recibirla o se descuenta
    de sus próximas ganancias. El Resumen y el reporte lo muestran aparte, como «pagado de más».
- **Ganancia acumulada:** libro por vendedor (causada − pagada). Se paga en Entregas, todo o una
  parte, desde el popup «Estado de cuenta», que lista los últimos 10 pagos con fecha, hora y quién
  los registró. Los créditos cobrados también muestran la hora. En una entrega corregida, esos pagos y
  créditos muestran la fecha y hora de la corrección (el dinero sigue contando en la fecha original).
- **Créditos anteriores que trae el repartidor:** en «Recibir el dinero», el bloque «¿Trae pago de
  créditos anteriores?» lista sus créditos sin pagar de días ya recibidos. Al marcar uno se suma
  **solo su valor** a «Debe entregar», sin porcentaje (la ganancia ya se causó el día de la venta) y
  sin usarlo para pagar su ganancia de hoy. Al recibir la cuenta, **solo los marcados** quedan
  pagados («cobrado en la entrega del …»); los demás siguen pendientes y vuelven a salir en su
  próxima entrega. Ejemplo: cobró $10.000 hoy, ganancia $3.980 → $6.020; trae $9.000 de un crédito
  del día anterior → debe entregar $15.020. La recepción guarda el total de créditos cobrados
  (columna en el reporte «Cuentas recibidas»).
- **Cobro de créditos:** la lista «Créditos de clientes por cobrar» (cliente, fecha, vendedor y valor) va
  debajo de los pasos, a su mismo ancho; cada crédito enlaza al día de la deuda, donde Gestión o Admin
  registran el pago en un popup con el medio (efectivo o transferencia). También se puede marcar
  cobrado antes de recibir la cuenta (desde aquí o desde En reparto).

## Ventas

Venta genérica de contado, por fuera de un despacho. La registran Super admin, Admin y Gestión
(Info no). Reglas en `operacion/ventas.py`.

- La lista es del día elegido, con el mismo navegador de días de Entregas (no deja ir a días futuros).
- **Nueva venta** (popup): productos con cantidad (el precio es el costo actual y queda guardado en
  la venta), fecha, medio de pago (efectivo o transferencia), cliente y nota opcionales.
- **Vendedor opcional:** si es un repartidor (por ejemplo, una venta extra después de entregar
  cuentas), su porcentaje de esa venta se congela en la venta y **se suma a su ganancia
  acumulada**, que se le paga en Entregas. Sin vendedor es una **venta directa**: no hay comisión y
  queda quién la registró.
- **Anular** pide motivo (queda en el historial). La venta deja de contar y su ganancia sale del
  saldo del vendedor con un movimiento «reversada» (el libro nunca borra, así los periodos ya
  cerrados no cambian); si ya se le pagó y el saldo no alcanza, no se puede anular.
- Un nombre escrito en Vendedor o Cliente sin elegirlo de la lista no se guarda: se pide elegirlo,
  para que una venta de un repartidor no quede como directa por error.
- Las ventas suman en el Resumen: ventas, recibido, ganancia de vendedores, utilidad, ventas por
  vendedor («Ventas directas»), qué se vende y barras por día.

## Reportes

Super admin, Admin y Gestión; los de Finanzas solo Admin y Super admin (`tablero/reportes.py`).
Se elige el periodo (Hoy, Esta semana, Este mes, Mes pasado o desde/hasta, máximo 400 días) y el
reporte, que se ve en pantalla de a **10 filas por página** (los totales siempre son de todo el
periodo). Las descargas y la impresión traen el reporte completo.

- **Ventas:** por día, por vendedor, por producto y el listado de ventas genéricas.
- **Operación:** despachos (producto por producto, con devoluciones), cuentas recibidas, entregas parciales,
  créditos pendientes (a hoy) y ganancia de repartidores (causada, pagada y saldo).
- **Finanzas:** estado de resultados (utilidad estimada), compras, nómina y gastos, y movimientos de caja.
- **Excel (.xlsx)** con la marca (`tablero/excel.py`, con `openpyxl`): banda vinotinto con el
  nombre del negocio, título, periodo y quién lo generó; encabezados crema con línea dorada, filas
  alternas, totales, negativos en rojo, fechas y pesos como números (se pueden sumar y filtrar),
  filtros y encabezado fijo, y lista para imprimir en una página de ancho. Ningún texto se vuelve
  fórmula.
- **CSV:** abre en Excel con tildes (UTF-8 con BOM), columnas separadas por `;`, pesos
  como números enteros y coma decimal en las cantidades. Un texto que empiece por `=`, `+`, `-` o
  `@` se escribe con `'` delante para que Excel no lo ejecute como fórmula.
- **Imprimir o PDF:** abre la versión con todas las filas (sin menú ni filtros) y el diálogo de
  impresión del navegador, que también permite guardarla como PDF.

## Resumen del negocio

Pantalla de inicio de Admin y Super admin (`tablero/kpis.py`). Se refresca sola cada minuto.

- **Meses anteriores:** el navegador **‹ mes ›** abre un mes ya terminado (`?mes=AAAA-MM`), completo y
  sin refresco. Muestra despachado, recibido, ganancia de vendedores (causada y pagada ese mes), ventas
  por día, en números, ventas por vendedor y qué se vende. Lo que siempre es «a hoy» no sale: por
  recibir, créditos por cobrar, saldos de ganancia, para atender, facturas por pagar y próximos pedidos.
  Si una cuenta de ese mes se recibe o corrige después, sus cifras cambian.

- **Hoy / Semana / Mes** cambian la fila de KPIs: despachado, recibido, por recibir (con la cuenta
  más vieja), créditos por cobrar y ganancia de vendedores de las cuentas cerradas (pagada y por pagar).
- **Ventas por día** del mes (o de la semana) con hoy resaltado, festivos y promedio diario.
- **En números:** utilidad estimada (ver [Cifras del Resumen](#cifras-del-resumen)). Compras, nómina y gastos salen
  de Finanzas; los rendimientos, pérdidas e intereses, de Movimientos de caja y solo se listan si hay.
- **Plata por fuera y deudas** (a hoy): invertido y prestado sin volver, lo ahorrado y lo que el negocio debe.
- **Ventas por vendedor**, **qué se vende** (Arepas vs Masa, devoluciones y los 3 productos más vendidos en pesos),
  **para atender** (cada alerta lleva a donde se resuelve; incluye las cuotas de préstamos por pagar o cobrar
  vencidas o que vencen en 3 días o menos, con su capital e interés) y **próximos pedidos** con festivos.
- Ventas = vendido (entregado − devuelto) por fecha de despacho, más las ventas genéricas activas
  por su fecha. Las cuentas cerradas y las ventas usan el porcentaje que se les aplicó.

## Finanzas

Solo Admin y Super admin. Compras, Nómina y Gastos
muestran el mes elegido (‹ mes ›), con KPIs, lista con total y barras del mes a la derecha.
Eliminar es borrado lógico y cada registro guarda su historial.

**Hora de los pagos** (nómina, compras y gastos pagados y movimientos de caja): es la hora en que se registró en
la app, no una que se escriba. Si se anotó un día distinto al del pago, dice «registrado el 28 dic, 3:45 p.m.».
Corregir un registro no cambia su hora; en compras y gastos, volver a «por pagar» la borra.

- **Compras** de insumos: fecha, proveedor (combobox con «Crear proveedor…»), qué se compró,
  valor, medio de pago (efectivo o transferencia) y nota.
- **Proveedores:** catálogo propio con teléfono y qué vende.
- **Nómina:** solo para empleados de **producción** (a los repartidores se les paga en Entregas).
  Conceptos: salario, horas extra, bonificación, anticipo u otro. **Un anticipo se descuenta solo
  del siguiente pago** del empleado (`finanzas/servicios.py`); la nómina del mes suma lo que salió
  de caja, sin contar dos veces el anticipo.
- **Gastos** por categoría: servicios públicos, arriendo, transporte, mantenimiento, combustible u
  otro.
- **Facturas por pagar (Compras y Gastos):** al registrarla, el interruptor **«Ya está pagada»**
  viene activado (pide el medio de pago). Si se apaga, queda **por pagar**, sin medio, con una
  **fecha límite opcional**.
  - En la lista, la columna **Pago** muestra «✓ Efectivo», «Por pagar · faltan 5 días» o
    «Vencida hace 2 días» (en rojo), con el enlace **«Registrar pago»**: popup con fecha y medio.
    Solo pago total; el historial guarda «Pago registrado».
  - El KPI **Por pagar** muestra el total, cuántas son y cuántas están vencidas, y abre la lista de
    las pendientes **de todos los meses**, la que vence primero arriba (`?estado=por_pagar`).
  - Una factura por pagar **cuenta en la utilidad desde la fecha de la factura** (el insumo ya se
    compró); la deuda se ve aparte. El reporte de Finanzas trae la columna Estado.
  - **Resumen del negocio:** tarjeta **«Facturas por pagar»** (total, lo vencido y las que vencen
    primero con los días que faltan) y alertas en «Para atender»: vencida (roja) o que vence en
    3 días o menos (aviso).
- Los totales del mes alimentan la **utilidad estimada** del Resumen (`finanzas/totales.py`).
- Por ahora no se guardan fotos de facturas.

### Movimientos de caja

Vista propia en Finanzas (`/movimientos-caja/`, reglas en `finanzas/caja.py`).

- **Lista** del mes con filtros por tipo, estado, persona o destino y fechas (desde/hasta, que se aplican con «Ver»). «Abierto» muestra
  todas las fechas, igual que el tipo «Ahorro», y cada ahorro muestra su total. Arriba, lo que está por
  fuera, lo ahorrado y lo que se debe.
- **Detalle** de cada movimiento: calendario de cuotas, devoluciones o abonos, cerrar y deshacer el cierre. En un ahorro: total,
  agregar, sacar y los registros con el total que quedó después de cada uno.
- El capital, el rendimiento o interés y lo recuperado de cada abono se guardan separados, con historial.

## Estructura

```
config/      settings y urls
core/        permisos por rol, Auditable, vista base de catálogos, búsqueda sin tildes, festivos, formato COP
usuarios/    modelo Usuario (documento + rol; correo opcional), ingreso, enlace para crear contraseña y vista Usuarios
catalogo/    Producto
personas/    Empleado y Cliente (y el comando seed_demo)
finanzas/    Proveedor, Compra, PagoNomina, Gasto y MovimientoCaja; anticipos, préstamos (caja.py) y totales
tablero/     consultas de los KPIs del Resumen del negocio y reportes (reportes.py)
ayuda/       guías de uso por módulo y su filtro por rol
operacion/   Despacho, Pedido, CuentaDia, Crédito, Recepción, Venta y comisiones; reglas (servicios.py,
             entregas.py, ventas.py) y cálculos de dinero
templates/   base.html (sidebar / rail / barra móvil), páginas de cuenta y 403
static/      tokens.css (colores y tipografía), app.css, logos, librerías JS y capturas de Ayuda
herramientas/ script que toma las capturas de Ayuda (solo en desarrollo)
```

## Decisiones pendientes

Marcadas en el código con `TODO(decidir)`:

- ¿Gestión puede desactivar empleados? Hoy solo Admin y Super admin.
- ¿Gestión puede desactivar clientes? Hoy solo Admin y Super admin.
- ¿Avisar al programar un pedido en un día festivo?
- ¿Qué hacer si al negocio le perdonan un préstamo recibido? Hoy no se puede cerrar debiendo.
