"""El contenido de Ayuda: una guía por módulo del menú y «Primeros pasos».

- Una tarea o un paso con `permiso` solo lo ve quien puede hacer esa acción (core/permisos.py).
- Los textos siguen el README («Reglas de negocio y cálculos» y la sección de cada vista): si cambia una
  regla o el nombre de un botón, se cambia también aquí.
- Las imágenes las genera herramientas/ayuda/capturar.py, siempre con datos inventados.
"""

from .modelo import PRIMEROS_PASOS, Captura, Guia, Paso, Tarea

INGRESO = Guia(
    PRIMEROS_PASOS,
    "Entrar a la app, moverte por el menú y usar los buscadores. Con esto puedes manejar cualquier módulo.",
    (
        Tarea(
            "Entrar a la app",
            (
                Paso(
                    "Escribe tu **número de documento** y tu **contraseña**, y toca **Ingresar**.",
                    Captura("primeros-pasos/ingresar", "Página de ingreso con los campos de documento y contraseña."),
                ),
            ),
            nota="después de 5 contraseñas equivocadas seguidas, el ingreso se bloquea 15 minutos. "
            "El Super admin puede desbloquearlo antes.",
        ),
        Tarea(
            "Si olvidaste la contraseña",
            (
                Paso("Pídele al Super admin un enlace nuevo. Te lo puede mandar por WhatsApp."),
                Paso("Abre el enlace y escribe tu contraseña nueva: mínimo 8 caracteres y que no sean solo números."),
                Paso("Entra con tu documento y la contraseña que acabas de crear."),
            ),
            intro="Se hace igual si solo quieres cambiarla.",
            nota="el enlace sirve una sola vez y vence en 3 días.",
        ),
        Tarea(
            "Moverte por el menú",
            (
                Paso(
                    "Usa el menú de la izquierda para cambiar de módulo. Solo aparecen los que puede usar tu rol. "
                    "En el celular, ábrelo con el botón de las tres rayas.",
                    Captura("primeros-pasos/menu", "Menú principal con los módulos disponibles.", celular=True),
                ),
                Paso("Toca el título de un grupo, como **Operación**, para plegarlo o abrirlo."),
                Paso("Arriba a la izquierda ves en qué parte de la app estás. La **casita** te lleva a tu pantalla de inicio."),
            ),
        ),
        Tarea(
            "Usar los buscadores",
            (
                Paso(
                    "Escribe una parte del nombre. No importan las tildes ni las mayúsculas, y a los empleados "
                    "también los encuentras por su apodo.",
                    Captura("primeros-pasos/buscador", "Buscador con lo escrito y la lista de resultados."),
                ),
                Paso("Toca el resultado, o muévete con las flechas del teclado y presiona **Enter**."),
                Paso("Para borrar y buscar otra cosa, toca la **x**."),
            ),
            nota="hay que elegir de la lista: un nombre escrito que no se eligió no queda guardado.",
        ),
        Tarea(
            "Entender los avisos",
            (
                Paso("Después de cada acción sale una tira de aviso a la derecha; en el celular, arriba."),
                Paso("**Verde**: quedó hecho. **Azul**: información. **Naranja**: advertencia."),
                Paso("**Roja**: hubo un error y **no se guardó**. Se queda en pantalla hasta que la cierres."),
            ),
        ),
        Tarea(
            "Dejar la app en el celular",
            (
                Paso("En iPhone: abre la app en el navegador, toca **Compartir** y luego **Agregar a pantalla de inicio**."),
                Paso("En Android: abre el **menú** del navegador y toca **Agregar a pantalla principal**."),
            ),
        ),
        Tarea(
            "Abrir la ayuda o cerrar sesión",
            (
                Paso(
                    "Toca tu nombre, arriba a la derecha. En el celular, tus iniciales.",
                    Captura("primeros-pasos/usuario", "Menú del usuario abierto con Ayuda y Cerrar sesión.", celular=True),
                ),
                Paso("Toca **Ayuda** para volver a estas guías, o **Cerrar sesión** para salir y confirma con **Sí, cerrar sesión**."),
            ),
        ),
    ),
)

RESUMEN = Guia(
    "resumen",
    "Cómo va el negocio de un vistazo: lo despachado, lo recibido, lo que falta por cobrar y lo que hay que atender.",
    (
        Tarea(
            "Leer las tarjetas de arriba",
            (
                Paso(
                    "Mira las cinco cifras principales. **Por recibir de vendedores** se puede tocar: te lleva a las cuentas pendientes.",
                    Captura("resumen/tarjetas", "Tarjetas del Resumen: despachado, recibido, por recibir, créditos y ganancia."),
                ),
                Paso("**Despachado** es lo que salió a reparto. **Recibido** es el dinero que ya entregaron, más las ventas de contado."),
                Paso("**Por recibir** y **Créditos por cobrar** suman lo pendiente de cualquier fecha."),
            ),
            nota="la página se actualiza sola cada minuto.",
        ),
        Tarea(
            "Cambiar el periodo",
            (
                Paso(
                    "Toca **Hoy**, **Semana** o **Mes** para cambiar las cifras.",
                    Captura("resumen/periodo", "Botones Hoy, Semana y Mes, y flechas para cambiar de mes."),
                ),
                Paso("Con las flechas **‹ ›** abres un mes anterior completo."),
            ),
            nota="en un mes anterior no sale lo que siempre es «a hoy»: por recibir, créditos por cobrar, facturas por pagar ni próximos pedidos.",
        ),
        Tarea(
            "Revisar la utilidad estimada",
            (
                Paso(
                    "En la tarjeta **en números** ves las ventas y todo lo que se les resta, hasta llegar a la **utilidad estimada**.",
                    Captura("resumen/numeros", "Tarjeta en números con ventas, costos y utilidad estimada."),
                ),
                Paso("Toca **Compras de insumos**, **Nómina pagada** o **Gastos** para ver el detalle."),
            ),
        ),
        Tarea(
            "Resolver lo que hay para atender",
            (
                Paso(
                    "En **Para atender** está lo urgente: cuentas atrasadas, facturas y cuotas por vencer.",
                    Captura("resumen/atender", "Lista Para atender con las alertas del negocio."),
                ),
                Paso("Toca una alerta: te lleva a donde se resuelve."),
            ),
        ),
    ),
)

REPORTES = Guia(
    "reportes",
    "Listados por periodo para revisar, descargar en Excel o imprimir.",
    (
        Tarea(
            "Ver un reporte",
            (
                Paso(
                    "Elige el reporte en la lista.",
                    Captura("reportes/elegir", "Página de Reportes con el reporte de ventas por día en pantalla."),
                ),
                Paso("Toca un periodo (**Hoy**, **Esta semana**, **Este mes** o **Mes pasado**), o escribe las fechas y toca **Ver**."),
            ),
            nota="el periodo puede ser de máximo 400 días. En pantalla salen 10 filas por página, pero los totales son de todo el periodo.",
        ),
        Tarea(
            "Descargarlo o imprimirlo",
            (
                Paso(
                    "Toca **Excel** para descargarlo listo para sumar y filtrar, o **CSV** si lo vas a usar en otro programa.",
                    Captura("reportes/descargar", "Botones Excel, CSV e Imprimir o PDF."),
                ),
                Paso("Toca **Imprimir o PDF** para imprimirlo. En la ventana de impresión también puedes elegir «Guardar como PDF»."),
            ),
            nota="lo que descargas o imprimes trae todas las filas, no solo las de la página.",
        ),
        Tarea(
            "Ver los reportes de Finanzas",
            (
                Paso(
                    "En el grupo **Finanzas** elige **Estado de resultados**, **Compras, nómina y gastos** o **Movimientos de caja**.",
                    Captura("reportes/finanzas", "Reporte Estado de resultados del mes."),
                ),
            ),
            permiso=("reportes", "finanzas"),
        ),
    ),
)

DESPACHOS = Guia(
    "despachos",
    "Aquí armas lo que se lleva cada repartidor y lo mandas a reparto.",
    (
        Tarea(
            "Armar un despacho",
            (
                Paso(
                    "Busca al **empleado** y elígelo de la lista.",
                    Captura("despachos/empleado", "Buscador de empleado con los repartidores encontrados."),
                ),
                Paso(
                    "Busca el **producto**, escribe la **cantidad** y toca **Agregar**, o presiona Enter.",
                    Captura("despachos/agregar", "Formulario para agregar un producto con su cantidad y subtotal."),
                ),
                Paso("Repite con cada producto. En **Frecuentes** agregas de un toque los que más se usan, con la cantidad que esté escrita."),
                Paso(
                    "Revisa la lista **Entregado**. Con el lápiz cambias la cantidad y con la caneca quitas el producto.",
                    Captura("despachos/lista", "Lista de productos entregados con los botones para cambiar y quitar."),
                ),
            ),
            nota="la fecha es la de hoy. Si el despacho es de otro día, cámbiala arriba antes de agregar productos.",
        ),
        Tarea(
            "Despachar",
            (
                Paso(
                    "Cuando todo esté completo, toca **Despachar** en la barra de abajo.",
                    Captura(
                        "despachos/despachar",
                        "Barra con el total del despacho y el botón Despachar.",
                        animacion=True,
                    ),
                ),
                Paso("La página queda limpia para el siguiente repartidor. El despacho ya se ve en **En reparto**, y su cuenta, en **Entregas**."),
            ),
        ),
        Tarea(
            "Corregir un despacho que ya salió",
            (
                Paso(
                    "Elige al empleado y toca **Editar despacho**.",
                    Captura("despachos/salido", "Despacho en reparto con los botones Ver despacho y Editar despacho."),
                ),
                Paso(
                    "Cambia lo que haga falta, escribe el motivo y toca **Guardar cambios**.",
                    Captura("despachos/editar", "Popup Editar despacho con empleado, fecha, productos y motivo."),
                ),
            ),
            permiso=("despachos", "editar"),
            nota="cuando la cuenta ya se recibió en Entregas, el despacho no se cambia. Si el repartidor se lleva algo más, regístralo en **Ventas**.",
        ),
        Tarea(
            "Descargar los despachos del día",
            (
                Paso("Elige la fecha arriba y toca **Exportar**. Se abre el reporte de despachos de ese día."),
                Paso("Desde ahí descárgalo en **Excel** o **CSV**, o imprímelo."),
            ),
        ),
    ),
)

_CREDITO = (
    Paso(
        "En la tarjeta del repartidor, toca **Agregar crédito**.",
        Captura(
            "en-reparto/agregar-credito",
            "Tarjeta de un repartidor con el botón Agregar crédito señalado.",
            celular=True,
            animacion=True,
            info=Captura(
                "en-reparto/agregar-credito-info",
                "Tarjeta de un repartidor con el botón Agregar crédito señalado.",
                celular=True,
            ),
        ),
    ),
    Paso("Busca al **cliente** que quedó debiendo. Si no existe, escríbelo y elige **Crear cliente**."),
    Paso(
        "Di qué quedó debiendo: **todo el despacho**, **algunos productos** con su cantidad, u **otro valor**.",
        Captura(
            "en-reparto/credito",
            "Popup Agregar crédito con el cliente, los productos y el valor de la deuda.",
            info=Captura("en-reparto/credito-info", "Popup Agregar crédito con el cliente, los productos y el valor de la deuda."),
        ),
    ),
    Paso("Toca **Agregar crédito** para guardarlo."),
)

EN_REPARTO = Guia(
    "en_reparto",
    "Lo que cada repartidor tiene en la calle, y los clientes que le quedaron debiendo.",
    (
        Tarea(
            "Ver qué hay en la calle",
            (
                Paso(
                    "Cada tarjeta es un repartidor, con sus productos y el total que se llevó.",
                    Captura(
                        "en-reparto/tarjetas",
                        "Tarjetas de En reparto con los productos de cada repartidor.",
                        celular=True,
                        info=Captura("en-reparto/tarjetas-info", "Tarjetas de En reparto con los productos de cada repartidor.", celular=True),
                    ),
                ),
                Paso("Arriba ves cuántos pedidos salieron, cuántos ya entregaron cuentas y cuántos faltan por recibir. Los que ya entregaron salen primero, en verde."),
                Paso("Usa las flechas o la fecha para ver otro día, y el buscador para ver un solo repartidor."),
                Paso("Toca **Ver detalle** para ver el porcentaje y lo que se le paga.", permiso=("despachos", "ver")),
            ),
            nota="la página se actualiza sola cada 30 segundos. «Cuentas entregadas» quiere decir que ya entregó el dinero de ese día.",
        ),
        Tarea(
            "Agregar un crédito",
            _CREDITO,
            permiso=("creditos", "crear"),
            intro="Regístralo cuando un cliente se quede con producto y no pague. Así, al entregar cuentas, ese valor no se le cobra al repartidor.",
            nota="el valor sale de los precios del despacho y no puede pasar de lo que se llevó el repartidor.",
        ),
        Tarea(
            "Marcar un crédito como cobrado",
            (
                Paso(
                    "Si el cliente le pagó directo al negocio, busca el crédito en la tarjeta y toca **Marcar cobrado**.",
                    Captura("en-reparto/cobrar", "Crédito pendiente en la tarjeta con el botón Marcar cobrado señalado."),
                ),
                Paso("Elige si fue en efectivo o por transferencia y toca **Registrar cobro**."),
            ),
            permiso=("creditos", "cobrar"),
            nota="el repartidor no entrega ese dinero, pero la venta sí cuenta para su ganancia. Si te equivocaste, usa **Deshacer cobro** antes de recibir la cuenta.",
        ),
        Tarea(
            "Corregir o quitar un crédito",
            (
                Paso("Toca el lápiz para cambiar el cliente o el valor, o la caneca para quitarlo."),
                Paso("Al quitarlo, confirma con **Sí, quitar**."),
            ),
            permiso=("creditos", "editar"),
            nota="solo se puede antes de recibir la cuenta, y si el crédito no está cobrado.",
        ),
    ),
)

CALENDARIO = Guia(
    "calendario",
    "Los pedidos que hay que entregar cada día, con los festivos de Colombia ya marcados.",
    (
        Tarea(
            "Ver los pedidos",
            (
                Paso(
                    "En el mes, cada pedido sale en su día de entrega. Toca uno para ver el detalle.",
                    Captura(
                        "calendario/mes",
                        "Calendario del mes con los pedidos en sus días.",
                        celular=True,
                        info=Captura("calendario/mes-info", "Calendario del mes con los pedidos en sus días.", celular=True),
                    ),
                ),
                Paso("Si un día tiene muchos pedidos, toca **+N más** para verlos todos. En el celular, toca los puntos del día."),
                Paso(
                    "Debajo está la lista **Pedidos programados**. Filtra por repartidor, por cliente o por estado.",
                    Captura(
                        "calendario/lista",
                        "Lista de pedidos programados con sus filtros.",
                        info=Captura("calendario/lista-info", "Lista de pedidos programados con sus filtros."),
                    ),
                ),
                Paso("Si el cliente tiene dirección, tócala para abrirla en Google Maps."),
            ),
        ),
        Tarea(
            "Programar un pedido",
            (
                Paso(
                    "Toca **Programar pedido**. En computador también puedes hacer doble clic en el día.",
                    Captura(
                        "calendario/programar",
                        "Botón Programar pedido, arriba a la derecha.",
                        animacion=True,
                        info=Captura("calendario/programar-info", "Botón Programar pedido, arriba a la derecha.", animacion=True),
                    ),
                ),
                Paso(
                    "Elige el **producto**, la **cantidad**, la **fecha** y la **hora** de entrega, y el **cliente**.",
                    Captura(
                        "calendario/formulario",
                        "Popup Programar pedido con los campos llenos.",
                        celular=True,
                        info=Captura("calendario/formulario-info", "Popup Programar pedido con los campos llenos.", celular=True),
                    ),
                ),
                Paso("Si el cliente no existe, escribe su nombre y elige **Crear cliente**. Ahí mismo puedes agregar la dirección."),
                Paso("El **repartidor** es opcional: si aún no sabes quién lo lleva, déjalo vacío."),
                Paso("Toca **Programar pedido** para guardarlo."),
            ),
            permiso=("calendario", "crear"),
            nota="no se programan pedidos en días que ya pasaron.",
        ),
        Tarea(
            "Asignar el pedido al repartidor",
            (
                Paso(
                    "En la lista, toca **Asignar** cuando el repartidor se lleve el pedido.",
                    Captura("calendario/asignar", "Pedido de la lista con el botón Asignar señalado."),
                ),
                Paso("El pedido pasa a **Asignado** y se suma al despacho de **hoy** de ese repartidor."),
                Paso("Si su cuenta de hoy ya se recibió, la app pregunta si lo sumas a la del día siguiente. La fecha de entrega del pedido no cambia."),
                Paso("Si no tiene repartidor, la app te pide elegirlo. Guárdalo y vuelve a tocar **Asignar**."),
            ),
            permiso=("calendario", "entregar"),
        ),
        Tarea(
            "Cambiar un pedido",
            (
                Paso("En la lista, toca el lápiz del pedido."),
                Paso("Corrige los datos y toca **Guardar cambios**."),
            ),
            permiso=("calendario", "editar"),
            nota="solo se cambian los pedidos activos.",
        ),
        Tarea(
            "Cancelar un pedido",
            (
                Paso(
                    "En la lista, toca la **x** del pedido y confirma con **Sí, cancelar pedido**.",
                    Captura("calendario/cancelar", "Confirmación para cancelar un pedido."),
                ),
            ),
            permiso=("calendario", "cancelar"),
            nota="un pedido cancelado no tiene vuelta atrás. Queda solo en el filtro **Cancelados**.",
        ),
    ),
)

ENTREGAS = Guia(
    "entregas",
    "Cuando el repartidor vuelve, aquí cierras su cuenta: lo que devolvió, lo que quedó fiado y el dinero que entrega, "
    "todo o una parte.",
    (
        Tarea(
            "Elegir la cuenta",
            (
                Paso(
                    "Toca la tarjeta del repartidor en **Por recibir hoy**.",
                    Captura("entregas/cuentas", "Tarjetas de las cuentas por recibir.", celular=True),
                ),
                Paso("Si la cuenta es de otro día, búscala en **Pendientes de todos los días** o cambia la fecha arriba."),
            ),
            nota="una cuenta aparece aquí cuando su despacho sale a reparto.",
        ),
        Tarea(
            "Anotar lo que devolvió",
            (
                Paso(
                    "En el paso 1, escribe cuánto trajo de vuelta de cada producto. Si no devolvió nada, sigue al paso 2.",
                    Captura("entregas/devoluciones", "Paso 1 con la cantidad devuelta de cada producto.", celular=True),
                ),
                Paso("Se guarda solo al recibir la cuenta. Para guardarlo antes, toca **Guardar cambios**."),
            ),
            permiso=("entregas", "recibir"),
        ),
        Tarea(
            "Anotar lo que quedó fiado",
            (
                Paso(
                    "En el paso 2, toca **Agregar crédito**. Los que se registraron en En reparto ya salen aquí.",
                    Captura("entregas/creditos", "Paso 2 con un crédito registrado y el botón Agregar crédito."),
                ),
                Paso("Elige el cliente y qué quedó debiendo, y guárdalo."),
            ),
            permiso=("creditos", "crear"),
            nota="lo fiado se descuenta del dinero que entrega el repartidor, pero sí cuenta para su ganancia.",
        ),
        Tarea(
            "Recibir el dinero",
            (
                Paso(
                    "En el paso 3, revisa la cuenta. **Debe entregar** es lo que tienes que recibir: su ganancia ya está descontada. "
                    "Si ya entregó una parte, dice **Falta por entregar**.",
                    Captura(
                        "entregas/recibir",
                        "Paso 3 con el desglose de la cuenta y el valor que debe entregar.",
                        celular=True,
                        animacion=True,
                    ),
                ),
                Paso("Cuenta el dinero y elige el medio de pago. En **Mixto**, escribe cuánto fue en efectivo y cuánto por transferencia."),
                Paso(
                    "Toca el botón de recibir y confirma con **Sí, recibir**.",
                    Captura("entregas/confirmar", "Confirmación con el valor que se va a recibir."),
                ),
            ),
            permiso=("entregas", "recibir"),
            nota="después de recibida, la cuenta ya no se edita. Solo el Super admin puede reabrirla. "
            "Si lo cobrado no alcanza para la ganancia del repartidor, lo que falta queda acumulado para pagárselo después.",
        ),
        Tarea(
            "Recibir una entrega parcial",
            (
                Paso("Cuando el repartidor trae solo una parte, abre su cuenta y revisa antes las devoluciones y los créditos."),
                Paso("En el paso 3, toca **Registrar entrega parcial**."),
                Paso(
                    "Escribe cuánto entrega, elige el medio de pago y toca **Registrar entrega**. Antes de guardar ves qué días cubre.",
                    Captura("entregas/parcial", "Popup Entrega parcial con el valor escrito y los días que cubre."),
                ),
                Paso(
                    "La cuenta sigue abierta. Cuando traiga el resto, recíbela como siempre.",
                    Captura("entregas/parciales", "Lista de entregas parciales de una cuenta."),
                ),
            ),
            permiso=("entregas", "recibir"),
            nota="si debe varios días, lo que entrega cubre primero el más viejo. La parcial siempre es menor que lo que falta: "
            "para entregar todo, recibe la cuenta.",
        ),
        Tarea(
            "Anular una entrega parcial",
            (
                Paso("Abre la cuenta y busca **Entregas parciales**."),
                Paso("Toca **Anular**, escribe por qué y confirma."),
            ),
            permiso=("entregas", "anular_abono"),
            intro="Para corregir un valor mal escrito.",
            nota="la anulada queda a la vista con su motivo. Si uno de los días que cubre ya se recibió, "
            "el Super admin tiene que reabrir esa entrega primero.",
        ),
        Tarea(
            "Recibir créditos de días anteriores",
            (
                Paso(
                    "Si el repartidor trae plata de un crédito viejo, abre **¿Trae pago de créditos anteriores?** antes de recibir.",
                    Captura("entregas/anteriores", "Lista de créditos anteriores con uno marcado."),
                ),
                Paso("Marca solo los que trajo pagados. Su valor se suma a **Debe entregar**."),
            ),
            permiso=("entregas", "recibir"),
            nota="sobre ese valor no se paga ganancia otra vez: ya se contó el día de la venta.",
        ),
        Tarea(
            "Recibir varios días juntos",
            (
                Paso(
                    "Cuando alguien lleva varios días sin entregar, sale un aviso rojo. Toca **Recibir los días juntos**.",
                    Captura("entregas/aviso-dias", "Aviso de un repartidor con varios días sin entregar cuentas."),
                ),
                Paso(
                    "Revisa cada día con **Revisar** y recibe todo en una sola entrega de dinero. Lo que ya entregó en parciales "
                    "se descuenta.",
                    Captura("entregas/juntos", "Tabla con los días que se reciben juntos."),
                ),
            ),
            permiso=("entregas", "recibir"),
        ),
        Tarea(
            "Pagar la ganancia acumulada",
            (
                Paso("En **Buscar vendedor**, elige al repartidor y toca **Estado de cuenta**."),
                Paso(
                    "En **Ganancia sin pagar**, toca **Pagar**.",
                    Captura("entregas/estado", "Popup Estado de cuenta con la ganancia sin pagar."),
                ),
                Paso("Escribe el valor, todo o una parte, y toca **Pagar**."),
            ),
            permiso=("entregas", "pagar_comision"),
        ),
        Tarea(
            "Registrar el pago de un crédito viejo",
            (
                Paso(
                    "Toca el crédito en **Créditos de clientes por cobrar**. Se abre el día de la deuda.",
                    Captura("entregas/por-cobrar", "Lista de créditos de clientes por cobrar."),
                ),
                Paso("En el paso 2, toca **Registrar pago**, elige el medio y guarda."),
            ),
            permiso=("creditos", "cobrar"),
            intro="Cuando el cliente le paga directo al negocio.",
        ),
        Tarea(
            "Reabrir una entrega",
            (
                Paso("Arriba, elige el **día del despacho** de esa cuenta y toca la pestaña **Recibidas**."),
                Paso(
                    "Abre la cuenta y toca **Reabrir entrega**.",
                    Captura("entregas/reabrir", "Popup Reabrir entrega con el comentario obligatorio."),
                ),
                Paso("Escribe por qué se reabre y confirma."),
                Paso("Corrige lo que haga falta y vuelve a recibirla."),
            ),
            permiso=("entregas", "reabrir"),
            nota="mientras está reabierta, su dinero y su ganancia no cuentan. Al recibirla otra vez, vuelven a contar en su fecha original.",
        ),
    ),
)

VENTAS = Guia(
    "ventas",
    "Ventas de contado que no salen en un despacho: en la fábrica, o algo extra de un repartidor que ya entregó cuentas.",
    (
        Tarea(
            "Registrar una venta",
            (
                Paso(
                    "Toca **Nueva venta**.",
                    Captura("ventas/nueva", "Página de Ventas con el botón Nueva venta señalado.", animacion=True),
                ),
                Paso(
                    "Elige los productos con su cantidad y el **medio de pago**.",
                    Captura("ventas/formulario", "Popup Nueva venta con un vendedor y un producto."),
                ),
                Paso(
                    "Si la hizo un repartidor, elígelo en **Vendedor**: su porcentaje se suma a su ganancia acumulada. "
                    "Si la hizo el negocio, déjalo vacío."
                ),
                Paso("Toca **Registrar venta**."),
            ),
            permiso=("ventas", "crear"),
            nota="aquí solo van ventas de contado. Lo fiado se registra como crédito en En reparto o en Entregas.",
        ),
        Tarea(
            "Ver las ventas de otro día",
            (Paso("Usa las flechas o la fecha de arriba. Toca **Ver** en una venta para abrir el detalle."),),
        ),
        Tarea(
            "Anular una venta",
            (
                Paso("Toca **Ver** en la venta y luego **Anular esta venta**."),
                Paso(
                    "Escribe el motivo y toca **Anular venta**.",
                    Captura("ventas/anular", "Detalle de una venta con el motivo para anularla."),
                ),
            ),
            permiso=("ventas", "anular"),
            nota="la venta deja de contar, pero el registro queda. Si al vendedor ya se le pagó esa ganancia y su saldo no alcanza, no se puede anular.",
        ),
    ),
)


def _crear(carpeta, boton, detalle, alt):
    """Los dos pasos de crear en un catálogo: abrir el popup y llenarlo."""
    return (
        Paso(f"Toca **{boton}**.", Captura(f"{carpeta}/lista", f"Lista con el botón {boton} señalado.")),
        Paso(detalle, Captura(f"{carpeta}/formulario", alt)),
        Paso("Toca **Guardar**. Los campos con * son obligatorios."),
    )


def _eliminar(vista, que, nota="deja de salir en listas y buscadores, pero lo que ya se registró no cambia."):
    return Tarea(
        f"Eliminar {que}",
        (Paso("Toca la caneca en su fila y confirma con **Sí, eliminar**."),),
        permiso=(vista, "eliminar"),
        nota=nota,
    )


PRODUCTOS = Guia(
    "productos",
    "Lo que se vende, con su costo por paquete o por kilo.",
    (
        Tarea(
            "Buscar un producto",
            (Paso("Escribe el nombre o el código (por ejemplo, PR-1001) en el buscador y elígelo."),),
        ),
        Tarea(
            "Crear un producto",
            _crear(
                "productos",
                "Nuevo producto",
                "Escribe el nombre, elige el tipo y pon el costo por unidad. **Arepas** se vende por paquete y **Masa**, por kilo.",
                "Popup Nuevo producto con nombre, tipo y costo.",
            ),
            permiso=("productos", "crear"),
        ),
        Tarea(
            "Cambiar el costo u otro dato",
            (Paso("Toca el lápiz en la fila del producto."), Paso("Corrige el dato y toca **Guardar**.")),
            permiso=("productos", "editar"),
            nota="el costo nuevo aplica de ahí en adelante. Lo que ya se despachó o vendió conserva el precio con que se registró.",
        ),
        _eliminar("productos", "un producto"),
    ),
)

EMPLEADOS = Guia(
    "empleados",
    "Los repartidores y las personas de producción.",
    (
        Tarea("Buscar un empleado", (Paso("Escribe su nombre, su apodo o su código en el buscador y elígelo."),)),
        Tarea(
            "Crear un empleado",
            _crear(
                "empleados",
                "Nuevo empleado",
                "Escribe sus datos y elige el tipo. El **repartidor** sale con despachos y gana un porcentaje; "
                "a **producción** se le paga por Nómina.",
                "Popup Nuevo empleado con nombre, apodo, tipo y porcentaje.",
            ),
            permiso=("empleados", "crear"),
            nota="revisa bien el **porcentaje de ganancia** antes de guardar: después solo lo cambian Admin y Super admin. "
            "El **apodo** es opcional y sirve para encontrarlo más rápido.",
        ),
        Tarea(
            "Cambiar sus datos",
            (Paso("Toca el lápiz en la fila del empleado."), Paso("Corrige el dato y toca **Guardar**.")),
            permiso=("empleados", "editar"),
        ),
        Tarea(
            "Cambiar el porcentaje de ganancia",
            (Paso("Toca el lápiz del repartidor, escribe el porcentaje nuevo y toca **Guardar**."),),
            permiso=("empleados", "cambiar_porcentaje"),
            nota="las cuentas que aún no se han recibido se liquidan con el porcentaje nuevo. Las recibidas conservan el que tenían.",
        ),
        _eliminar("empleados", "un empleado"),
    ),
)

CLIENTES = Guia(
    "clientes",
    "Los clientes de los pedidos y los créditos, con su negocio y su dirección.",
    (
        Tarea("Buscar un cliente", (Paso("Escribe su nombre, el de su negocio o su código en el buscador y elígelo."),)),
        Tarea(
            "Crear un cliente",
            _crear(
                "clientes",
                "Nuevo cliente",
                "Escribe el nombre, el teléfono y el negocio.",
                "Popup Nuevo cliente con los datos de contacto.",
            ),
            permiso=("clientes", "crear"),
            nota="también puedes crearlo sin salir de lo que estás haciendo, desde el buscador de clientes de un pedido, un crédito o una venta.",
        ),
        Tarea(
            "Poner la dirección",
            (
                Paso(
                    "Llena la vía, los números y el barrio. Si no tiene, elige **Sin nomenclatura** y escribe el barrio, "
                    "la vereda o cómo llegar.",
                    Captura("clientes/direccion", "Campos de la dirección con la vista previa y el botón Probar en el mapa."),
                ),
                Paso("Mira cómo queda y toca **Probar en el mapa** para comprobar que Google Maps la encuentra."),
                Paso("Si el mapa no la ubica bien, pega el enlace de Google Maps del negocio."),
            ),
            permiso=("clientes", "crear"),
            nota="la dirección sale en los pedidos del calendario para que el repartidor la abra de un toque.",
        ),
        Tarea(
            "Cambiar sus datos",
            (Paso("Toca el lápiz en la fila del cliente."), Paso("Corrige el dato y toca **Guardar**.")),
            permiso=("clientes", "editar"),
        ),
        _eliminar("clientes", "un cliente"),
    ),
)


def _facturas(vista, que, nueva):
    """Lo que Compras y Gastos hacen igual: dejar por pagar y pagar después."""
    return (
        Tarea(
            f"Dejar {que} por pagar",
            (
                Paso(
                    f"En **{nueva}**, apaga **Ya está pagada**.",
                    Captura(f"{vista}/por-pagar", "Interruptor Ya está pagada apagado y el campo de fecha límite."),
                ),
                Paso("Si sabes hasta cuándo hay plazo, escribe la **fecha límite**. El Resumen avisa desde 3 días antes."),
                Paso("Toca **Guardar**."),
            ),
            permiso=(vista, "crear"),
            nota="cuenta en la utilidad desde la fecha de la factura, aunque todavía no se haya pagado.",
        ),
        Tarea(
            "Registrar el pago",
            (
                Paso(
                    "Busca la factura y toca **Registrar pago**. En la tarjeta **Por pagar** están las pendientes de todos los meses.",
                    Captura(f"{vista}/pagar", "Factura pendiente con el botón Registrar pago señalado."),
                ),
                Paso("Escribe la fecha, elige el medio y toca **Registrar pago**."),
            ),
            permiso=(vista, "editar"),
            nota="se paga completa: no se registran abonos.",
        ),
        Tarea(
            "Corregir o eliminar",
            (
                Paso("Toca el lápiz para corregir, o la caneca para eliminar."),
                Paso("Para ver otro mes, usa las flechas **‹ ›** de arriba."),
            ),
            permiso=(vista, "editar"),
        ),
    )


COMPRAS = Guia(
    "compras",
    "Los insumos que compra el negocio, pagados o por pagar.",
    (
        Tarea(
            "Registrar una compra",
            _crear(
                "compras",
                "Nueva compra",
                "Elige el **proveedor**, escribe qué se compró y el valor, y elige cómo se pagó. "
                "Si el proveedor no existe, escríbelo y elige **Crear proveedor**.",
                "Popup Nueva compra con proveedor, detalle y valor.",
            ),
            permiso=("compras", "crear"),
        ),
        *_facturas("compras", "una compra", "Nueva compra"),
    ),
)

GASTOS = Guia(
    "gastos",
    "Servicios, arriendo, transporte y todo lo que se paga y no es insumo ni nómina.",
    (
        Tarea(
            "Registrar un gasto",
            _crear(
                "gastos",
                "Nuevo gasto",
                "Elige la **categoría**, escribe en qué se gastó y el valor, y elige cómo se pagó.",
                "Popup Nuevo gasto con categoría, detalle y valor.",
            ),
            permiso=("gastos", "crear"),
        ),
        *_facturas("gastos", "un gasto", "Nuevo gasto"),
    ),
)

NOMINA = Guia(
    "nomina",
    "Los pagos a los empleados de producción. A los repartidores se les paga en Entregas.",
    (
        Tarea(
            "Registrar un pago",
            (
                Paso(
                    "Toca **Nuevo pago**.",
                    Captura("nomina/lista", "Página de Nómina con el botón Nuevo pago señalado.", animacion=True),
                ),
                Paso(
                    "Elige el **empleado**, el **concepto**, el valor y el medio de pago.",
                    Captura("nomina/formulario", "Popup Nuevo pago con empleado, concepto y valor."),
                ),
                Paso("Toca **Guardar**."),
            ),
            permiso=("nomina", "crear"),
        ),
        Tarea(
            "Dar un anticipo",
            (
                Paso("Registra un pago con el concepto **Anticipo**."),
                Paso("En el siguiente pago de ese empleado, la app descuenta el anticipo sola y te muestra cuánto recibe."),
            ),
            permiso=("nomina", "crear"),
        ),
        Tarea(
            "Descontar un préstamo",
            (
                Paso(
                    "Si el empleado tiene un préstamo, al elegirlo sale **Abono a préstamo**. Escribe cuánto abona.",
                    Captura("nomina/prestamo", "Abono a préstamo dentro del pago de nómina."),
                ),
                Paso("Revisa cuánto recibe y toca **Guardar**. Si no va a abonar, déjalo vacío."),
            ),
            permiso=("nomina", "crear"),
            nota="la nómina sigue contando el pago completo; lo abonado baja el préstamo. Ese abono solo se corrige desde Nómina.",
        ),
        Tarea(
            "Corregir o eliminar un pago",
            (Paso("Toca el lápiz para corregir, o la caneca para eliminar."),),
            permiso=("nomina", "editar"),
        ),
    ),
)

PROVEEDORES = Guia(
    "proveedores",
    "A quién se le compra, con su teléfono y lo que vende.",
    (
        Tarea(
            "Crear un proveedor",
            _crear(
                "proveedores",
                "Nuevo proveedor",
                "Escribe el nombre, el teléfono y qué vende.",
                "Popup Nuevo proveedor con sus datos.",
            ),
            permiso=("proveedores", "crear"),
            nota="también puedes crearlo desde el buscador de proveedor al registrar una compra.",
        ),
        Tarea(
            "Cambiar sus datos",
            (Paso("Toca el lápiz en la fila del proveedor, corrige y toca **Guardar**."),),
            permiso=("proveedores", "editar"),
        ),
        _eliminar("proveedores", "un proveedor"),
    ),
)

CAJA = Guia(
    "movimientos_caja",
    "La plata que entra o sale y no es venta, compra, nómina ni gasto: aportes, retiros, inversiones, ahorros y préstamos.",
    (
        Tarea(
            "Registrar un movimiento",
            _crear(
                "movimientos-caja",
                "Nuevo movimiento",
                "Elige el **tipo**, el valor y si fue en efectivo o por banco. Según el tipo, se piden más datos.",
                "Popup Nuevo movimiento con los tipos disponibles.",
            ),
            permiso=("movimientos_caja", "crear"),
            nota="**Aporte** es plata que el dueño pone; **Retiro**, la que saca. Ninguno cambia la ganancia del negocio.",
        ),
        Tarea(
            "Manejar una inversión",
            (
                Paso("Registra el movimiento con el tipo **Inversión** y a dónde se fue la plata."),
                Paso("Cuando vuelva plata, abre la inversión y toca **Registrar devolución**. Escribe todo lo que volvió."),
                Paso(
                    "Primero se recupera lo invertido; lo que sobre es rendimiento y suma a la ganancia.",
                    Captura("movimientos-caja/inversion", "Detalle de una inversión con lo recuperado y lo que falta."),
                ),
            ),
            permiso=("movimientos_caja", "crear"),
        ),
        Tarea(
            "Guardar o sacar de un ahorro",
            (
                Paso("Crea el ahorro una sola vez, con el tipo **Ahorro** y lo que tiene al empezar."),
                Paso(
                    "Después ábrelo y usa **Agregar al ahorro** o **Sacar**. Arriba siempre ves el total.",
                    Captura("movimientos-caja/ahorro", "Detalle de un ahorro con el total y los botones Sacar y Agregar."),
                ),
            ),
            permiso=("movimientos_caja", "crear"),
            nota="un ahorro no se cierra ni da ganancia. Si llega a dar intereses, regístralos como aporte del dueño.",
        ),
        Tarea(
            "Registrar un préstamo con cuotas",
            (
                Paso("Elige **Préstamo recibido** si le prestaron al negocio, o **Préstamo otorgado** si el negocio prestó."),
                Paso(
                    "Escribe a cuántos meses y el interés mensual. La app calcula la cuota.",
                    Captura("movimientos-caja/prestamo", "Popup con los meses, el interés y la cuota mensual calculada."),
                ),
                Paso(
                    "En el detalle están las cuotas con su fecha. Para anotar un pago, toca **Registrar abono**.",
                    Captura("movimientos-caja/cuotas", "Calendario de cuotas de un préstamo con su estado."),
                ),
            ),
            permiso=("movimientos_caja", "crear"),
            nota="el interés es un porcentaje sobre todo lo prestado, igual cada mes. Un préstamo se cierra solo al quedar pagado.",
        ),
        Tarea(
            "Cerrar lo que ya no va a volver",
            (
                Paso(
                    "Abre la inversión o el préstamo otorgado y toca **Cerrar**.",
                    Captura("movimientos-caja/cerrar", "Popup Cerrar con lo que queda como pérdida."),
                ),
                Paso("Revisa lo que queda como pérdida, escribe el motivo y toca **Cerrar movimiento**."),
            ),
            permiso=("movimientos_caja", "cerrar"),
            nota="si te equivocaste, usa **Deshacer cierre**. Si después te pagan, regístralo en el mismo movimiento: cuenta como pérdida recuperada.",
        ),
    ),
)

USUARIOS = Guia(
    "usuarios",
    "Quién puede entrar a la app y qué puede hacer cada rol.",
    (
        Tarea(
            "Ver los usuarios y sus roles",
            (
                Paso(
                    "En la lista ves el documento, el rol y si cada usuario está activo. "
                    "Debajo está **Qué puede hacer cada rol**.",
                    Captura("usuarios/roles", "Explicación de lo que puede hacer cada rol."),
                ),
            ),
        ),
        Tarea(
            "Crear un usuario",
            (
                Paso("Toca **Nuevo usuario**.", Captura("usuarios/lista", "Lista de usuarios con el botón Nuevo usuario señalado.")),
                Paso(
                    "Escribe su nombre y su número de documento, y elige el rol. Toca **Guardar**.",
                    Captura("usuarios/formulario", "Popup Nuevo usuario con nombre, documento y rol."),
                ),
                Paso(
                    "Copia el enlace que aparece y mándaselo, por ejemplo por WhatsApp. Con ese enlace crea su contraseña.",
                    Captura("usuarios/enlace", "Enlace de un solo uso con el botón Copiar."),
                ),
            ),
            permiso=("usuarios", "crear"),
            nota="el enlace se muestra una sola vez, sirve una sola vez y vence en 3 días.",
        ),
        Tarea(
            "Ayudar a alguien que olvidó la contraseña",
            (
                Paso(
                    "Toca el botón del enlace en su fila.",
                    Captura("usuarios/acciones", "Botones de la fila de un usuario, con el del enlace señalado."),
                ),
                Paso("Copia el enlace nuevo y mándaselo."),
            ),
            permiso=("usuarios", "editar"),
        ),
        Tarea(
            "Desbloquear el ingreso",
            (Paso("Si alguien falló la contraseña 5 veces, en su fila sale un candado. Tócalo para que pueda volver a intentar."),),
            permiso=("usuarios", "editar"),
            nota="si no lo desbloqueas, el bloqueo se quita solo a los 15 minutos.",
        ),
        Tarea(
            "Cambiar el rol o los datos",
            (Paso("Toca el lápiz en su fila, haz el cambio y toca **Guardar**."),),
            permiso=("usuarios", "editar"),
        ),
        Tarea(
            "Desactivar un usuario",
            (Paso("Toca el botón de desactivar en su fila y confirma con **Sí, desactivar**."),),
            permiso=("usuarios", "desactivar"),
            nota="ya no puede entrar, pero su historial queda igual. Para volver a activarlo, elige **Inactivos** en el filtro "
            "de la lista, toca el lápiz en su fila, enciende **Activo** y guarda.",
        ),
    ),
)

GUIAS = {
    guia.vista: guia
    for guia in (
        INGRESO, RESUMEN, REPORTES, DESPACHOS, EN_REPARTO, CALENDARIO, ENTREGAS, VENTAS, PRODUCTOS, EMPLEADOS,
        CLIENTES, COMPRAS, NOMINA, GASTOS, PROVEEDORES, CAJA, USUARIOS,
    )
}
