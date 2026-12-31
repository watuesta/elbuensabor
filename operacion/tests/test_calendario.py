from datetime import date, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format

from catalogo.models import Producto
from core.tests.utils import crear_usuario
from operacion import servicios
from operacion.models import CuentaDia, Despacho, DespachoItem, Pedido
from personas.models import Cliente
from usuarios.models import Usuario

from .utils import crear_empleado, crear_producto

R = Usuario.Rol


class BaseCalendario(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.info = crear_usuario(R.INFO)
        cls.carlos = crear_empleado(cls.gestion)
        cls.paquete = crear_producto(cls.gestion)
        cls.masa = crear_producto(cls.gestion, "MASA AMARILLA SIN SAL KG", Producto.Tipo.MASA, 1800)
        cls.cliente = Cliente(primer_nombre="Marta", primer_apellido="Prueba", nombre_negocio="Tienda Ejemplo")
        cls.cliente.registrar_autor(cls.gestion)
        cls.cliente.save()
        cls.hoy = timezone.localdate()

    def pedido(self, producto=None, cantidad="5", dias=4, **campos):
        pedido = Pedido(
            producto=producto or self.masa,
            cantidad=Decimal(cantidad),
            fecha_entrega=self.hoy + timedelta(days=dias),
            hora_entrega=time(8, 0),
            cliente=self.cliente,
            empleado=self.carlos,
            **campos,
        )
        pedido.registrar_autor(self.gestion)
        pedido.save()
        return pedido


class ServiciosCalendarioTests(BaseCalendario):
    def test_caso_carlos_del_mockup(self):
        # Carlos tenía 50 paquetes + 10 kg; con el pedido #1 (5 kg) quedó con 50 paquetes + 15 kg.
        servicios.agregar_item(self.carlos, self.hoy, self.paquete, Decimal("50"), self.gestion)
        servicios.agregar_item(self.carlos, self.hoy, self.masa, Decimal("10"), self.gestion)
        pedido = self.pedido()
        item = servicios.entregar_al_empleado(pedido, self.gestion)
        despacho = Despacho.objects.get(empleado=self.carlos, fecha=self.hoy)
        kg = sum(i.cantidad for i in despacho.items.all() if i.producto == self.masa)
        self.assertEqual(kg, Decimal("15"))
        self.assertEqual(despacho.total, 127000)
        self.assertEqual((item.origen, item.pedido, item.total), (DespachoItem.Origen.CALENDARIO, pedido, 9000))
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.ENTREGADO)
        self.assertEqual(pedido.entregado_por, self.gestion)
        self.assertEqual(pedido.valor, 9000)

    def test_entregar_crea_el_despacho_si_no_existe(self):
        servicios.entregar_al_empleado(self.pedido(), self.gestion)
        self.assertEqual(Despacho.objects.get().fecha, self.hoy)  # cuentas de hoy, no del día de entrega

    def test_entregar_suma_aunque_el_despacho_ya_salio(self):
        item = servicios.agregar_item(self.carlos, self.hoy, self.paquete, Decimal("50"), self.gestion)
        servicios.despachar(item.despacho, self.gestion)
        servicios.entregar_al_empleado(self.pedido(), self.gestion)
        self.assertEqual(item.despacho.items.count(), 2)

    def test_transiciones_invalidas(self):
        entregado = self.pedido()
        servicios.entregar_al_empleado(entregado, self.gestion)
        cancelado = self.pedido()
        servicios.cancelar_pedido(cancelado, self.gestion)
        for accion in (servicios.entregar_al_empleado, servicios.cancelar_pedido):
            for pedido in (entregado, cancelado):
                with self.subTest(accion=accion.__name__, estado=pedido.estado), self.assertRaises(ValidationError):
                    accion(pedido, self.gestion)
        self.assertEqual(DespachoItem.objects.count(), 1)  # el cancelado no se asignó a nadie

    def test_producto_sin_costo_no_se_entrega(self):
        sin_costo = crear_producto(self.gestion, "MASA BLANCA POR KG", Producto.Tipo.MASA, None)
        pedido = self.pedido(producto=sin_costo)
        with self.assertRaisesMessage(ValidationError, "no tiene costo"):
            servicios.entregar_al_empleado(pedido, self.gestion)
        pedido.refresh_from_db()
        self.assertTrue(pedido.activo)


class VistasCalendarioTests(BaseCalendario):
    def datos(self, **cambios):
        return {
            "producto": self.masa.pk,
            "cantidad": "8",
            "fecha_entrega": (self.hoy + timedelta(days=7)).isoformat(),
            "hora_entrega": "09:00",
            "cliente": self.cliente.pk,
            "empleado": self.carlos.pk,
            **cambios,
        }

    def test_filtros_cambian_la_vista_sin_recargar(self):
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("calendario"))
        sin_recargar = 'hx-boost="true" hx-target="#trabajo" hx-select="#trabajo" hx-swap="outerHTML show:none"'
        self.assertContains(pagina, f'aria-label="Filtrar por estado" {sin_recargar}')
        self.assertContains(pagina, f'aria-label="Vistas del calendario" {sin_recargar}')

    def test_direccion_del_cliente_en_la_lista_y_el_popup(self):
        pedido = self.pedido()
        self.client.force_login(self.gestion)
        mes = {"mes": pedido.fecha_entrega.strftime("%Y-%m")}
        lista, popup = reverse("calendario"), reverse("pedido_ver", args=[pedido.pk])
        self.assertNotContains(self.client.get(lista, mes), "google.com/maps")

        Cliente.objects.filter(pk=self.cliente.pk).update(
            formato_direccion="NOMENCLATURA", via_tipo="CARRERA", via_numero="5", via_cruce="10", via_placa="20", municipio="Ibagué"
        )
        enlace = "https://www.google.com/maps/search/?api=1&amp;query=Carrera%205%20%23%2010-20%2C%20Ibagu%C3%A9%2C%20Tolima%2C%20Colombia"
        for usuario in (self.gestion, self.info):  # Info también la ve
            self.client.force_login(usuario)
            self.assertContains(self.client.get(lista, mes), enlace)
            self.assertContains(self.client.get(popup), enlace)

    def test_direccion_por_campos_e_indicaciones_en_el_detalle(self):
        pedido = self.pedido()
        Cliente.objects.filter(pk=self.cliente.pk).update(
            formato_direccion="SIN_NOMENCLATURA", barrio="Vereda Ejemplo", municipio="Ibagué", indicaciones="Portón verde"
        )
        mes = {"mes": pedido.fecha_entrega.strftime("%Y-%m")}
        for usuario in (self.gestion, self.info):
            self.client.force_login(usuario)
            lista = self.client.get(reverse("calendario"), mes)
            self.assertContains(lista, "Vereda Ejemplo, Ibagué")
            self.assertNotContains(lista, "Portón verde")
            self.assertContains(self.client.get(reverse("pedido_ver", args=[pedido.pk])), "Portón verde")

    def test_el_pedido_abre_el_enlace_pegado(self):
        pedido = self.pedido()
        Cliente.objects.filter(pk=self.cliente.pk).update(
            formato_direccion="SIN_NOMENCLATURA", barrio="Centro", municipio="Ibagué", enlace_maps="https://maps.app.goo.gl/AbC123"
        )
        mes = {"mes": pedido.fecha_entrega.strftime("%Y-%m")}
        for usuario in (self.gestion, self.info):
            self.client.force_login(usuario)
            for respuesta in (self.client.get(reverse("calendario"), mes), self.client.get(reverse("pedido_ver", args=[pedido.pk]))):
                self.assertContains(respuesta, 'href="https://maps.app.goo.gl/AbC123"')
                self.assertNotContains(respuesta, "maps/search")

    def test_programar_pedido(self):
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("pedido_programar"), self.datos(), HTTP_HX_REQUEST="true")
        self.assertEqual(respuesta["HX-Redirect"], reverse("calendario"))
        pedido = Pedido.objects.get()
        self.assertEqual((pedido.estado, pedido.cantidad, pedido.creado_por), (Pedido.Estado.ACTIVO, Decimal("8"), self.gestion))
        self.assertEqual(pedido.valor, 14400)  # 8 kg × $1.800 (mockup)

    def test_programar_valida(self):
        self.client.force_login(self.gestion)
        ayer = (self.hoy - timedelta(days=1)).isoformat()
        respuesta = self.client.post(
            reverse("pedido_programar"), self.datos(fecha_entrega=ayer, cliente="", cantidad="0"), HTTP_HX_REQUEST="true"
        )
        self.assertContains(respuesta, "anterior a hoy")
        self.assertContains(respuesta, "Elige un cliente")
        self.assertContains(respuesta, "mayor que cero")
        self.assertFalse(Pedido.objects.exists())

    def test_info_programa_pero_no_entrega_ni_ve_montos(self):
        pedido = self.pedido()
        self.client.force_login(self.info)
        respuesta = self.client.post(reverse("pedido_programar"), self.datos())
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Pedido.objects.latest("pk").creado_por, self.info)
        pagina = self.client.get(reverse("calendario"), {"mes": pedido.fecha_entrega.strftime("%Y-%m")})
        self.assertContains(pagina, "MASA AMARILLA SIN SAL KG")
        self.assertNotContains(pagina, "$9.000")
        self.assertNotContains(pagina, reverse("pedido_entregar", args=[pedido.pk]))
        popup = self.client.get(reverse("pedido_programar"))
        self.assertNotContains(popup, "Valor estimado")
        self.assertContains(popup, "Crear cliente")  # creación rápida de clientes: también Info
        for url in ("pedido_entregar", "pedido_cancelar"):
            self.assertEqual(self.client.post(reverse(url, args=[pedido.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("pedido_editar", args=[pedido.pk])).status_code, 403)

    def test_entregar_y_cancelar_desde_la_lista(self):
        uno, dos = self.pedido(), self.pedido(dias=5)
        self.client.force_login(self.gestion)
        self.client.post(reverse("pedido_entregar", args=[uno.pk]))
        self.client.post(reverse("pedido_cancelar", args=[dos.pk]))
        uno.refresh_from_db()
        dos.refresh_from_db()
        self.assertEqual((uno.estado, dos.estado), (Pedido.Estado.ENTREGADO, Pedido.Estado.CANCELADO))
        # Un pedido entregado o cancelado ya no se edita.
        self.assertEqual(self.client.get(reverse("pedido_editar", args=[dos.pk])).status_code, 403)

    def test_calendario_marca_festivos_y_pestana_despachados(self):
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("calendario"), {"mes": "2026-12"})
        self.assertContains(pagina, "Festivo · Navidad")
        self.assertContains(pagina, "Inmaculada")
        self.assertContains(pagina, "Año Nuevo")  # 1 ene aparece en la última semana
        entregado = self.pedido()
        servicios.entregar_al_empleado(entregado, self.gestion)
        self.pedido(dias=6)  # activo: no va en Despachados
        despachados = self.client.get(reverse("calendario"), {"vista": "asignados"})
        self.assertEqual(list(despachados.context["despachados"]), [entregado])

    def test_filtros_de_la_lista(self):
        juan = crear_empleado(self.gestion, "Juan")
        uno = self.pedido()
        otro = Pedido(producto=self.paquete, cantidad=1, fecha_entrega=uno.fecha_entrega, hora_entrega=time(7, 30),
                      cliente=self.cliente, empleado=juan)
        otro.registrar_autor(self.gestion)
        otro.save()
        servicios.cancelar_pedido(otro, self.gestion)
        self.client.force_login(self.gestion)
        mes = uno.fecha_entrega.strftime("%Y-%m")
        # «Todos» deja fuera los cancelados: el de Juan solo sale en su filtro.
        pagina = self.client.get(reverse("calendario"), {"mes": mes, "empleado": juan.pk, "estado": "todos"})
        self.assertEqual(list(pagina.context["pedidos"]), [])
        pagina = self.client.get(reverse("calendario"), {"mes": mes, "empleado": juan.pk, "estado": "cancelados"})
        self.assertEqual(list(pagina.context["pedidos"]), [otro])
        pagina = self.client.get(reverse("calendario"), {"mes": mes, "estado": "activos"})
        self.assertEqual(list(pagina.context["pedidos"]), [uno])
        self.assertEqual((pagina.context["conteos"]["todos"], pagina.context["conteos"]["cancelados"]), (1, 1))
        self.assertEqual(self.client.get(reverse("calendario"), {"mes": "basura", "empleado": "x"}).status_code, 200)


class CorreccionesCalendarioTests(BaseCalendario):
    def test_linea_del_calendario_no_se_cambia_ni_se_quita(self):
        item = servicios.entregar_al_empleado(self.pedido(), self.gestion)
        with self.assertRaisesMessage(ValidationError, "viene del pedido"):
            servicios.quitar_item(item, self.gestion)
        with self.assertRaisesMessage(ValidationError, "viene del pedido"):
            servicios.cambiar_cantidad(item, Decimal("1"), self.gestion)
        despacho = item.despacho
        for filas in ([], [(item.pk, self.paquete, Decimal("5"))], [(item.pk, self.masa, Decimal("2"))]):
            with self.subTest(filas=filas), self.assertRaises(ValidationError):
                servicios.editar_despacho(despacho, self.carlos, self.hoy, filas, "", self.gestion)
        juan = crear_empleado(self.gestion, "Juan")
        with self.assertRaisesMessage(ValidationError, "otro empleado"):
            servicios.editar_despacho(despacho, juan, self.hoy, [(item.pk, self.masa, Decimal("5"))], "", self.gestion)
        # Sí se pueden agregar otros productos dejando la línea del calendario igual.
        servicios.editar_despacho(
            despacho, self.carlos, self.hoy, [(item.pk, self.masa, Decimal("5")), (None, self.paquete, Decimal("2"))], "", self.gestion
        )
        self.assertEqual(despacho.items.count(), 2)

    def test_editar_despacho_muestra_el_codigo_del_pedido(self):
        pedido = self.pedido()
        item = servicios.entregar_al_empleado(pedido, self.gestion)
        self.client.force_login(self.gestion)
        self.assertContains(self.client.get(reverse("despacho_editar", args=[item.despacho_id])), pedido.codigo)

    def test_editar_no_deshace_una_entrega(self):
        pedido = self.pedido()
        self.client.force_login(self.gestion)
        url = reverse("pedido_editar", args=[pedido.pk])
        self.client.get(url)
        servicios.entregar_al_empleado(pedido, self.gestion)  # otro usuario lo entrega mientras tanto
        datos = {"producto": self.masa.pk, "cantidad": "9", "fecha_entrega": pedido.fecha_entrega.isoformat(),
                 "hora_entrega": "10:00", "cliente": self.cliente.pk, "empleado": self.carlos.pk}
        self.assertEqual(self.client.post(url, datos).status_code, 403)
        pedido.refresh_from_db()
        self.assertEqual((pedido.estado, pedido.cantidad), (Pedido.Estado.ENTREGADO, Decimal("5")))

    def test_editar_con_cliente_desactivado(self):
        pedido = self.pedido()
        self.cliente.activo = False
        self.cliente.save()
        self.client.force_login(self.gestion)
        datos = {"producto": self.masa.pk, "cantidad": "5", "fecha_entrega": pedido.fecha_entrega.isoformat(),
                 "hora_entrega": "11:30", "cliente": self.cliente.pk, "empleado": self.carlos.pk}
        self.client.post(reverse("pedido_editar", args=[pedido.pk]), datos)
        pedido.refresh_from_db()
        self.assertEqual(pedido.hora_entrega, time(11, 30))

    def test_no_se_programa_producto_sin_costo(self):
        sin_costo = crear_producto(self.gestion, "MASA BLANCA POR KG", Producto.Tipo.MASA, None)
        self.client.force_login(self.gestion)
        datos = {"producto": sin_costo.pk, "cantidad": "1", "fecha_entrega": (self.hoy + timedelta(days=2)).isoformat(),
                 "hora_entrega": "08:00", "cliente": self.cliente.pk, "empleado": self.carlos.pk}
        self.assertContains(self.client.post(reverse("pedido_programar"), datos), "debe tener costo")
        self.assertFalse(Pedido.objects.exists())

    def test_info_no_recibe_el_costo_al_volver_con_errores(self):
        self.client.force_login(self.info)
        datos = {"producto": self.masa.pk, "cantidad": "1'+alert(1)+'", "fecha_entrega": "", "hora_entrega": "",
                 "cliente": self.cliente.pk, "empleado": self.carlos.pk}
        respuesta = self.client.post(reverse("pedido_programar"), datos)
        self.assertContains(respuesta, "costo: null")
        self.assertNotContains(respuesta, "1800")
        self.assertContains(respuesta, "\\u0027")  # la comilla escapada para JavaScript

    def test_meses_extremos(self):
        self.client.force_login(self.gestion)
        for mes in ("9999-12", "1-1", "0-0", "2026-13"):
            self.assertEqual(self.client.get(reverse("calendario"), {"mes": mes}).status_code, 200)


class OrdenPedidosProgramadosTests(BaseCalendario):
    def test_lo_mas_reciente_arriba_en_cada_estado(self):
        # Tres pedidos del mismo mes: el día 20 a las 7:00 y a las 9:00, y el día 10.
        primero = self.hoy.replace(day=1)
        pedidos = []
        for dia, hora in ((10, time(8, 0)), (20, time(7, 0)), (20, time(9, 0))):
            pedido = Pedido(producto=self.masa, cantidad=Decimal("1"), fecha_entrega=primero.replace(day=dia),
                            hora_entrega=hora, cliente=self.cliente, empleado=self.carlos)
            pedido.registrar_autor(self.gestion)
            pedido.save()
            pedidos.append(pedido)
        dia10, dia20_temprano, dia20_tarde = pedidos
        servicios.cancelar_pedido(dia10, self.gestion)
        self.client.force_login(self.gestion)
        mes = f"{primero:%Y-%m}"
        for estado, esperado in (
            ("todos", [dia20_tarde, dia20_temprano]),  # sin los cancelados
            ("activos", [dia20_tarde, dia20_temprano]),
            ("cancelados", [dia10]),
        ):
            with self.subTest(estado=estado):
                pagina = self.client.get(reverse("calendario"), {"mes": mes, "estado": estado})
                self.assertEqual(list(pagina.context["pedidos"]), esperado)

    def test_lista_con_encabezado_de_columnas(self):
        self.pedido()
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("calendario"), {"mes": f"{self.hoy + timedelta(days=4):%Y-%m}"})
        self.assertContains(pagina, 'class="pedidos__cabeza')


class PaginacionYDobleClicTests(BaseCalendario):
    def setUp(self):
        self.client.force_login(self.gestion)

    def test_pedidos_programados_de_a_diez(self):
        pedidos = [self.pedido(cantidad=str(n + 1)) for n in range(12)]  # mismo día y hora: manda el más nuevo
        mes = f"{pedidos[0].fecha_entrega:%Y-%m}"
        primera = self.client.get(reverse("calendario"), {"mes": mes})
        self.assertEqual(len(primera.context["pedidos"]), 10)
        self.assertContains(primera, "Pedidos 1–10 de 12")
        self.assertContains(primera, f"?mes={mes}&amp;estado=activos&pagina=2")
        segunda = self.client.get(reverse("calendario"), {"mes": mes, "pagina": "2", "empleado": self.carlos.pk})
        self.assertEqual(len(segunda.context["pedidos"]), 2)
        self.assertContains(segunda, f"empleado={self.carlos.pk}&pagina=1")  # conserva el filtro
        # Lo más reciente arriba también entre páginas.
        self.assertEqual(primera.context["pedidos"][0], pedidos[-1])

    def test_doble_clic_en_dias_de_hoy_en_adelante(self):
        pagina = self.client.get(reverse("calendario"))
        self.assertContains(pagina, f"?fecha={self.hoy:%Y-%m-%d}&volver=")
        self.assertContains(pagina, "dblclick[!event.target.closest('.chip-dia, .dia__puntos')]")
        ayer = self.hoy - timedelta(days=1)
        if ayer.month == self.hoy.month:
            self.assertNotContains(pagina, f"?fecha={ayer:%Y-%m-%d}&volver=")

    def test_popup_llega_con_la_fecha(self):
        manana = self.hoy + timedelta(days=1)
        popup = self.client.get(reverse("pedido_programar"), {"fecha": manana.isoformat()}, HTTP_HX_REQUEST="true")
        self.assertContains(popup, f'value="{manana:%Y-%m-%d}"')
        pasado = self.client.get(reverse("pedido_programar"), {"fecha": "2001-01-01"}, HTTP_HX_REQUEST="true")
        self.assertNotContains(pasado, 'value="2001-01-01"')

    def test_info_tambien_programa_con_doble_clic(self):
        self.client.force_login(self.info)
        self.assertContains(self.client.get(reverse("calendario")), "dia--programable")

    def test_programar_vuelve_a_la_primera_pagina(self):
        volver = reverse("calendario") + "?mes=2026-12&estado=todos&pagina=3"
        datos = {"producto": self.masa.pk, "cantidad": "2", "fecha_entrega": (self.hoy + timedelta(days=1)).isoformat(),
                 "hora_entrega": "08:00", "cliente": self.cliente.pk, "empleado": self.carlos.pk, "volver": volver}
        respuesta = self.client.post(reverse("pedido_programar"), datos, HTTP_HX_REQUEST="true")
        self.assertEqual(respuesta["HX-Redirect"], reverse("calendario") + "?mes=2026-12&estado=todos")


class CanceladosYMasPedidosTests(BaseCalendario):
    def setUp(self):
        self.client.force_login(self.gestion)

    def test_cancelados_fuera_de_todos_y_del_calendario(self):
        vigente = self.pedido()
        cancelado = self.pedido()
        servicios.cancelar_pedido(cancelado, self.gestion)
        mes = f"{vigente.fecha_entrega:%Y-%m}"
        pagina = self.client.get(reverse("calendario"), {"mes": mes, "estado": "todos"})
        self.assertEqual(list(pagina.context["pedidos"]), [vigente])
        self.assertEqual((pagina.context["conteos"]["todos"], pagina.context["conteos"]["cancelados"]), (1, 1))
        chips = [p for semana in pagina.context["semanas"] for dia in semana for p in dia["pedidos"]]
        self.assertEqual(chips, [vigente])
        self.assertNotContains(pagina, "leyenda__color--cancelado")
        cancelados = self.client.get(reverse("calendario"), {"mes": mes, "estado": "cancelados"})
        self.assertEqual(list(cancelados.context["pedidos"]), [cancelado])

    def test_mas_de_tres_pedidos_en_un_dia(self):
        pedidos = [self.pedido(cantidad=str(n + 1)) for n in range(5)]
        dia = pedidos[0].fecha_entrega
        pagina = self.client.get(reverse("calendario"), {"mes": f"{dia:%Y-%m}"})
        casilla = next(d for semana in pagina.context["semanas"] for d in semana if d["fecha"] == dia)
        cupo = 2 if casilla["festivo"] else 3
        self.assertEqual(len(casilla["visibles"]), cupo - 1)
        self.assertEqual(casilla["mas"], 5 - (cupo - 1))
        self.assertContains(pagina, f"+{casilla['mas']} más")
        popup = self.client.get(reverse("pedidos_dia", args=[dia.isoformat()]), HTTP_HX_REQUEST="true")
        for pedido in pedidos:
            self.assertContains(popup, f"{pedido.codigo} ")
        self.assertContains(popup, "Programar otro este día")

    def test_hasta_tres_caben_sin_mas(self):
        from operacion.views_calendario import chips_del_dia

        self.assertEqual(chips_del_dia([1, 2, 3], None), ([1, 2, 3], 0))
        self.assertEqual(chips_del_dia([1, 2, 3, 4], None), ([1, 2], 2))
        self.assertEqual(chips_del_dia([1, 2, 3], "Navidad"), ([1], 2))  # el festivo ocupa un lugar

    def test_dia_invalido(self):
        self.assertEqual(self.client.get(reverse("pedidos_dia", args=["2026-13-01"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("pedidos_dia", args=["x"])).status_code, 404)


class FiltroPorDefectoTests(BaseCalendario):
    def test_abre_en_activos_y_todos_va_al_final(self):
        activo, entregado = self.pedido(), self.pedido()
        servicios.entregar_al_empleado(entregado, self.gestion)
        self.client.force_login(self.gestion)
        mes = f"{activo.fecha_entrega:%Y-%m}"
        for consulta in ({"mes": mes}, {"mes": mes, "estado": "basura"}):
            with self.subTest(consulta=consulta):
                pagina = self.client.get(reverse("calendario"), consulta)
                self.assertEqual(pagina.context["estado"], "activos")
                self.assertEqual(list(pagina.context["pedidos"]), [activo])
        html = pagina.content.decode()
        posiciones = [html.index(f">{texto} (") for texto in ("Activos", "Asignados", "Cancelados", "Todos")]
        self.assertEqual(posiciones, sorted(posiciones))
        todos = self.client.get(reverse("calendario"), {"mes": mes, "estado": "todos"})
        self.assertCountEqual(todos.context["pedidos"], [activo, entregado])
        # Cambiar de mes conserva el filtro elegido.
        for paso in (todos.context["anterior"], todos.context["siguiente"]):
            self.assertContains(todos, f'href="?mes={paso:%Y-%m}&estado=todos"')
        self.assertContains(todos, 'data-login-url="' + reverse("login") + '"')


class PedidoSinRepartidorTests(BaseCalendario):
    HTMX = {"HTTP_HX_REQUEST": "true"}

    def setUp(self):
        self.client.force_login(self.gestion)

    def sin_repartidor(self, **campos):
        pedido = self.pedido(**campos)
        pedido.empleado = None
        pedido.save()
        return pedido

    def datos(self, **cambios):
        return {"producto": self.masa.pk, "cantidad": "5", "fecha_entrega": (self.hoy + timedelta(days=4)).isoformat(),
                "hora_entrega": "08:00", "cliente": self.cliente.pk, "empleado": "", "empleado_texto": "", **cambios}

    def test_programar_sin_repartidor(self):
        for usuario in (self.gestion, self.info):
            with self.subTest(rol=usuario.rol):
                self.client.force_login(usuario)
                self.client.post(reverse("pedido_programar"), self.datos(), **self.HTMX)
                pedido = Pedido.objects.latest("pk")
                self.assertEqual((pedido.empleado, pedido.creado_por), (None, usuario))

    def test_nombre_escrito_sin_elegir_no_se_guarda(self):
        respuesta = self.client.post(reverse("pedido_programar"), self.datos(empleado_texto="Carl"), **self.HTMX)
        self.assertContains(respuesta, "Elige el repartidor de la lista")
        self.assertContains(respuesta, "texto: 'Carl'")
        self.assertFalse(Pedido.objects.exists())

    def test_entregar_sin_repartidor_pide_asignarlo(self):
        pedido = self.sin_repartidor()
        for cabeceras in (self.HTMX, {}):  # popup con HTMX; página completa sin JavaScript
            with self.subTest(cabeceras=cabeceras):
                respuesta = self.client.post(reverse("pedido_entregar", args=[pedido.pk]), **cabeceras)
                self.assertContains(respuesta, "Elige un repartidor antes de asignar")
                self.assertContains(respuesta, reverse("pedido_editar", args=[pedido.pk]) + "?enfocar=empleado")
                self.assertNotIn("HX-Redirect", respuesta)
        pedido.refresh_from_db()
        self.assertTrue(pedido.activo)
        self.assertFalse(Despacho.objects.exists())
        with self.assertRaises(servicios.PedidoSinRepartidor):
            servicios.entregar_al_empleado(pedido, self.gestion)

    def test_asignar_y_entregar(self):
        pedido = self.sin_repartidor()
        url = reverse("pedido_editar", args=[pedido.pk])
        self.assertContains(self.client.get(url, {"enfocar": "empleado"}, **self.HTMX), 'placeholder="Sin repartidor por ahora" autofocus')
        self.assertNotContains(self.client.get(url, **self.HTMX), 'por ahora" autofocus')
        self.client.post(url, self.datos(empleado=self.carlos.pk, empleado_texto="Carlos Prueba"), **self.HTMX)
        respuesta = self.client.post(reverse("pedido_entregar", args=[pedido.pk]), **self.HTMX)
        self.assertEqual(respuesta["HX-Redirect"], reverse("calendario"))
        pedido.refresh_from_db()
        self.assertEqual((pedido.estado, pedido.empleado), (Pedido.Estado.ENTREGADO, self.carlos))
        self.assertEqual(Despacho.objects.get().empleado, self.carlos)

    def test_quitar_el_repartidor_y_cancelar(self):
        pedido = self.pedido()
        self.client.post(reverse("pedido_editar", args=[pedido.pk]), self.datos())
        pedido.refresh_from_db()
        self.assertIsNone(pedido.empleado)
        self.client.post(reverse("pedido_cancelar", args=[pedido.pk]))
        pedido.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.CANCELADO)

    def test_se_ve_sin_repartidor(self):
        pedido = self.sin_repartidor()
        dia = pedido.fecha_entrega
        for url in (reverse("calendario") + f"?mes={dia:%Y-%m}", reverse("pedido_ver", args=[pedido.pk]), reverse("pedidos_dia", args=[dia.isoformat()])):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "Sin repartidor")


class CuentaDeHoyRecibidaTests(BaseCalendario):
    def setUp(self):
        self.manana = self.hoy + timedelta(days=1)
        self.cerrar(self.hoy)
        self.client.force_login(self.gestion)

    def cerrar(self, fecha):
        """Un despacho de ese día con su cuenta ya recibida."""
        despacho = Despacho.objects.create(
            empleado=self.carlos, fecha=fecha, estado=Despacho.Estado.EN_REPARTO, creado_por=self.gestion
        )
        CuentaDia.objects.create(despacho=despacho, estado=CuentaDia.Estado.RECIBIDA, creado_por=self.gestion)

    def asignar(self, pedido, **datos):
        return self.client.post(reverse("pedido_entregar", args=[pedido.pk]), datos, HTTP_HX_REQUEST="true")

    def test_sin_confirmar_pregunta_y_no_cambia_nada(self):
        pedido = self.pedido(dias=0)
        respuesta = self.asignar(pedido)
        self.assertContains(respuesta, "La cuenta de hoy ya se recibió")
        self.assertContains(respuesta, f'name="dia" value="{self.manana.isoformat()}"')
        pedido.refresh_from_db()
        self.assertTrue(pedido.activo)
        self.assertEqual(Despacho.objects.count(), 1)

    def test_confirmado_se_suma_a_manana_sin_cambiar_la_fecha_de_entrega(self):
        for dias in (0, 6):  # para hoy y con fecha futura
            with self.subTest(dias=dias):
                pedido = self.pedido(dias=dias)
                respuesta = self.asignar(pedido, dia=self.manana.isoformat())
                self.assertEqual(respuesta["HX-Redirect"], reverse("calendario"))
                pedido.refresh_from_db()
                self.assertEqual(pedido.item_despacho.despacho.fecha, self.manana)
                self.assertEqual(pedido.fecha_entrega, self.hoy + timedelta(days=dias))
        self.assertFalse(Despacho.objects.get(fecha=self.hoy).items.exists())
        self.assertTrue(Despacho.objects.get(fecha=self.manana).abierto)

    def test_si_manana_tambien_esta_recibida_propone_el_dia_siguiente(self):
        self.cerrar(self.manana)
        with self.assertRaises(servicios.CuentaDeHoyRecibida) as aviso:
            servicios.entregar_al_empleado(self.pedido(), self.gestion)
        self.assertEqual(aviso.exception.dia, self.hoy + timedelta(days=2))

    def test_un_dia_distinto_o_invalido_vuelve_a_preguntar(self):
        pedido = self.pedido()
        for dia in (self.hoy.isoformat(), (self.hoy + timedelta(days=5)).isoformat(), "basura"):
            with self.subTest(dia=dia):
                self.assertContains(self.asignar(pedido, dia=dia), "La cuenta de hoy ya se recibió")
        pedido.refresh_from_db()
        self.assertTrue(pedido.activo)

    def test_lista_y_detalle_muestran_el_dia_de_la_cuenta(self):
        pedido = self.pedido()
        servicios.entregar_al_empleado(pedido, self.gestion, self.manana)
        texto = f"cuentas de Carlos del {date_format(self.manana, 'j b')}"
        mes = {"mes": pedido.fecha_entrega.strftime("%Y-%m"), "estado": "asignados"}
        self.assertContains(self.client.get(reverse("calendario"), mes), texto)
        self.assertContains(self.client.get(reverse("pedido_ver", args=[pedido.pk])), texto)

    def test_si_reabren_la_cuenta_de_hoy_no_se_suma_a_un_dia_sin_confirmar(self):
        CuentaDia.objects.update(estado=CuentaDia.Estado.EN_PROCESO)
        pedido = self.pedido()
        with self.assertRaisesMessage(ValidationError, "cambiaron"):
            servicios.entregar_al_empleado(pedido, self.gestion, self.manana)
        pedido.refresh_from_db()
        self.assertTrue(pedido.activo)
