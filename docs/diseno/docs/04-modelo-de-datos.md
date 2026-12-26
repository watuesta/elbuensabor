# 04 · Modelo de datos (propuesta)

Propuesta para arrancar; ajústala si encuentras algo mejor, pero respeta las reglas de `02-reglas-de-negocio.md`.
Dinero en COP como `PositiveIntegerField` (o `DecimalField(max_digits=12, decimal_places=0)`).

## Base común

```python
class Auditable(models.Model):          # abstracto, lo heredan casi todos
    creado_por      = FK(Usuario, PROTECT, related_name="+")
    creado_en       = DateTimeField(auto_now_add=True)
    actualizado_por = FK(Usuario, PROTECT, null=True, related_name="+")
    actualizado_en  = DateTimeField(auto_now=True)
    class Meta: abstract = True
```

Considera además un historial de cambios (p. ej. `django-simple-history`) para despachos, cuentas y créditos: el popup *Editar despacho* pide un "motivo del cambio".

## usuarios

```python
class Usuario(AbstractUser):
    class Rol(TextChoices): SUPER_ADMIN, ADMIN, GESTION, INFO
    rol = CharField(choices=Rol)
    # is_active = desactivar usuario. Alta por enlace para crear contraseña.
```

## catalogo

```python
class Producto(Auditable):
    class Tipo(TextChoices): MASA, AREPAS
    class Unidad(TextChoices): KG, PAQUETE
    nombre         = CharField(unique=True)        # "PAQUETE AREPA 300 X12 UND"
    tipo           = CharField(choices=Tipo)
    unidad         = CharField(choices=Unidad)     # derivada del tipo en save()
    costo_unitario = PositiveIntegerField(null=True)  # el mockup muestra un producto sin costo → alerta
    activo         = BooleanField(default=True)
```

## personas

```python
class Empleado(Auditable):
    primer_nombre, segundo_nombre(blank), primer_apellido, segundo_apellido(blank)
    celular             = CharField
    fecha_nacimiento    = DateField(null=True, blank=True)
    porcentaje_ganancia = DecimalField(max_digits=5, decimal_places=2)  # solo Admin/Super admin lo edita
    activo              = BooleanField(default=True)

class Cliente(Auditable):
    primer_nombre, segundo_nombre(blank), primer_apellido, segundo_apellido(blank)
    telefono          = CharField(blank=True)
    nombre_negocio    = CharField(blank=True)
    formato_direccion = CharField(NOMENCLATURA | SIN_NOMENCLATURA, blank=True)  # vacío = sin dirección
    via_tipo, via_numero, via_cruce, via_placa, complemento, barrio, municipio  (blank=True)
    via_numero_sector, via_cruce_sector, via_placa_sector (SUR | ESTE)          (blank=True)
    indicaciones, enlace_maps (solo https de Google Maps)                       (blank=True)
    # propiedades: direccion (texto que se muestra) y url_mapa
```

## operacion

```python
class Pedido(Auditable):                      # Calendario de pedidos
    class Estado(TextChoices): ACTIVO, ENTREGADO, CANCELADO
    producto, cantidad (Decimal), fecha_hora_entrega
    cliente  = FK(Cliente)
    empleado = FK(Empleado, null=True)        # sin repartidor hasta asignarlo; obligatorio para asignar
    estado   = CharField(default=ACTIVO)
    entregado_en, entregado_por               # al "Asignar al repartidor"

class Despacho(Auditable):                    # un empleado + un día
    class Estado(TextChoices): ABIERTO, EN_REPARTO
    empleado = FK(Empleado); fecha = DateField
    estado; despachado_en, despachado_por
    class Meta: unique_together = ("empleado", "fecha")

class DespachoItem(Auditable):
    class Origen(TextChoices): MANUAL, CALENDARIO
    despacho = FK(Despacho, related_name="items")
    producto, cantidad, precio_unitario (copiado del producto), total
    origen; pedido = OneToOne(Pedido, null=True)

class CuentaDia(Auditable):                   # vista Entregas
    class Estado(TextChoices): PENDIENTE, EN_PROCESO, RECIBIDA
    despacho = OneToOne(Despacho)
    porcentaje_aplicado = Decimal             # foto del % al cerrar
    total_entregado, total_devuelto, total_vendido, total_creditos, comision
    comision_modo = CharField(choices=[PAGAR_HOY, ACUMULAR])  # hoy siempre PAGAR_HOY
    dinero_esperado
    recepcion = FK("Recepcion", null=True)

class Devolucion(Auditable):
    cuenta = FK(CuentaDia); item = FK(DespachoItem); cantidad_devuelta

class Credito(Auditable):                     # venta a crédito
    cliente = FK(Cliente); vendedor = FK(Empleado); cuenta = FK(CuentaDia)
    valor; fecha; detalle(blank)
    pagado = BooleanField(default=False); pagado_en, pagado_por   # cobro posterior: por definir

class Recepcion(Auditable):                   # puede cubrir varios días ("recibir 3 días juntos")
    vendedor = FK(Empleado)
    monto_recibido
    medio_pago = CharField(choices=[EFECTIVO, TRANSFERENCIA, MIXTO])
    monto_efectivo, monto_transferencia       # si es mixto
    diferencia

class Reapertura(Auditable):                  # el Super admin reabrió una entrega recibida
    recepcion = FK(Recepcion, related_name="reaperturas")   # Recepcion.reabierta mientras se corrige
    comentario; antes (JSON: lo que se había recibido)

class ComisionMovimiento(Auditable):          # libro de comisiones del vendedor
    empleado; cuenta = FK(CuentaDia, null=True)
    tipo = [CAUSADA, PAGADA]; valor
    # saldo acumulado = Σ causadas − Σ pagadas
```

## finanzas (sin mockup aún)

```python
class Compra(Auditable):     fecha, proveedor, detalle, valor
class PagoNomina(Auditable): fecha, empleado, concepto, valor
class Gasto(Auditable):      fecha, categoria, detalle, valor
```

## Índices y consultas clave

- `Despacho(fecha)`, `Despacho(empleado, fecha)` — vistas del día y Resumen.
- `CuentaDia(estado)` — "Por recibir" y alertas de días sin entregar.
- `Pedido(fecha_hora_entrega, estado)` — calendario mensual y próximos pedidos.
- `Credito(pagado, cliente)` — créditos por cobrar.
- Endpoints de autocompletar: `/buscar/empleados?q=`, `/buscar/productos?q=`, `/buscar/clientes?q=` (por nombre, apellido y negocio, insensible a tildes y mayúsculas), y `POST /clientes/rapido/` para crear cliente desde el combobox.
