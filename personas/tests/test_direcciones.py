"""Dirección del cliente por campos, enlaces de Google Maps y migración del texto libre."""

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.urls import reverse

from core.tests.utils import crear_usuario
from personas.direcciones import url_busqueda, validar_enlace_maps
from personas.models import Cliente
from usuarios.models import Usuario

NOMBRE = {"primer_nombre": "Marta", "primer_apellido": "Prueba"}
NOMENCLATURA = {
    "formato_direccion": "NOMENCLATURA",
    "via_tipo": "CALLE",
    "via_numero": "10A Bis",
    "via_cruce": "# 5",
    "via_placa": "- 20",
    "complemento": "Local 2",
    "barrio": "Centro",
    "municipio": "Ibagué",
}


class EnlaceMapsTests(SimpleTestCase):
    def test_acepta_enlaces_de_google_maps(self):
        for enlace in (
            "https://maps.app.goo.gl/AbC123",
            "https://goo.gl/maps/AbC123",
            "https://www.google.com/maps/place/Ibagu%C3%A9",
            "https://google.com.co/maps?q=4.4,-75.2",
            "https://maps.google.com/?q=4.4,-75.2",
            "https://maps.google.com/maps?q=4.4,-75.2",
        ):
            with self.subTest(enlace):
                validar_enlace_maps(enlace)

    def test_rechaza_lo_demas(self):
        for enlace in (
            "javascript:alert(1)",
            "http://maps.app.goo.gl/AbC123",
            "https://ejemplo.com/maps",
            "https://google.com.otro.com/maps",
            "https://google.com@otro.com/maps",
            "https://otro.com\\@google.com/maps",
            "https://www.google.com/url?q=https://otro.com",
            "https://www.google.com/mapsx",
            "https://maps.google.com/url?q=https://otro.com",
            "https://maps.google.com.co/url?q=https://otro.com",
            "https://www.google.com:443/maps/x",
            "https://www.google.com/maps/../url?q=x",
            "https://maps.app.goo.gl/",
            "maps.app.goo.gl/AbC123",
        ):
            with self.subTest(enlace), self.assertRaises(ValidationError):
                validar_enlace_maps(enlace)


class DireccionClienteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(Usuario.Rol.GESTION)

    def setUp(self):
        self.client.force_login(self.gestion)

    def crear(self, **datos):
        return self.client.post(reverse("clientes"), {**NOMBRE, **datos}, HTTP_HX_REQUEST="true")

    def test_con_nomenclatura(self):
        self.crear(**NOMENCLATURA, indicaciones="Portón verde")
        cliente = Cliente.objects.get()
        self.assertEqual((cliente.via_cruce, cliente.via_placa), ("5", "20"))  # sin «#» ni «-» de más
        self.assertEqual(cliente.direccion, "Calle 10A Bis # 5-20, Local 2, Centro, Ibagué")
        # La búsqueda lleva barrio, municipio, Tolima y Colombia; el local no.
        self.assertEqual(cliente.url_mapa, url_busqueda("Calle 10A Bis # 5-20, Centro, Ibagué, Tolima, Colombia"))

    def test_el_enlace_pegado_manda(self):
        self.crear(**NOMENCLATURA, enlace_maps="https://maps.app.goo.gl/AbC123")
        self.assertEqual(Cliente.objects.get().url_mapa, "https://maps.app.goo.gl/AbC123")

    def test_un_enlace_largo_se_guarda_completo(self):
        enlace = "https://www.google.com/maps/place/" + "x" * 900
        self.crear(**NOMENCLATURA, enlace_maps=enlace)
        self.assertEqual(Cliente.objects.get().url_mapa, enlace)

    def test_sin_nomenclatura(self):
        self.crear(**{**NOMENCLATURA, "formato_direccion": "SIN_NOMENCLATURA", "complemento": "", "barrio": "Vereda Ejemplo"})
        cliente = Cliente.objects.get()
        self.assertEqual((cliente.via_tipo, cliente.via_numero), ("", ""))  # los campos ocultos se vacían
        self.assertEqual(cliente.direccion, "Vereda Ejemplo, Ibagué")
        self.assertEqual(cliente.url_mapa, url_busqueda("Vereda Ejemplo, Ibagué, Tolima, Colombia"))

    def test_sin_nomenclatura_solo_con_indicaciones(self):
        self.crear(formato_direccion="SIN_NOMENCLATURA", municipio="Ibagué", indicaciones="Junto al puente")
        cliente = Cliente.objects.get()
        self.assertEqual((cliente.direccion, cliente.url_mapa), ("Sin nomenclatura, Ibagué", ""))

    def test_sin_nomenclatura_no_valida_los_campos_ocultos(self):
        self.crear(formato_direccion="SIN_NOMENCLATURA", barrio="Centro", municipio="Ibagué",
                   via_placa="44 Sur", via_placa_sector="ESTE")
        cliente = Cliente.objects.get()
        self.assertEqual((cliente.via_placa, cliente.via_placa_sector), ("", ""))

    def test_sin_nomenclatura_exige_barrio_o_indicaciones(self):
        respuesta = self.crear(formato_direccion="SIN_NOMENCLATURA", municipio="Ibagué", complemento="Local 2")
        self.assertContains(respuesta, "Escribe el barrio o vereda, o las indicaciones")
        self.assertFalse(Cliente.objects.exists())

    def test_incompleta_no_se_guarda_y_conserva_lo_escrito(self):
        respuesta = self.crear(**{**NOMENCLATURA, "via_placa": "", "municipio": ""})
        self.assertContains(respuesta, "Falta este dato de la dirección.", count=2)
        self.assertContains(respuesta, 'value="10A Bis"')
        self.assertFalse(Cliente.objects.exists())

    def test_solo_el_municipio_escrito_no_es_direccion(self):
        self.crear(formato_direccion="NOMENCLATURA", municipio="Ibagué", via_tipo="")
        cliente = Cliente.objects.get()
        self.assertEqual((cliente.formato_direccion, cliente.municipio, cliente.direccion, cliente.url_mapa), ("", "", "", ""))

    def test_sur_y_este_junto_a_numero_cruce_y_placa(self):
        base = {**NOMENCLATURA, "via_numero": "15", "via_cruce": "10", "via_placa": "44", "complemento": "", "barrio": ""}
        self.crear(**base, via_placa_sector="SUR")
        self.assertEqual(Cliente.objects.get().direccion, "Calle 15 # 10-44 Sur, Ibagué")
        Cliente.objects.all().delete()
        self.crear(**base, via_numero_sector="SUR", via_cruce_sector="ESTE")
        self.assertEqual(Cliente.objects.get().direccion, "Calle 15 Sur # 10 Este-44, Ibagué")

    def test_sur_escrito_en_la_casilla_pasa_al_selector(self):
        self.crear(**{**NOMENCLATURA, "via_placa": "44 sur", "via_cruce": "10Este"})
        cliente = Cliente.objects.get()
        self.assertEqual((cliente.via_placa, cliente.via_placa_sector), ("44", "SUR"))
        self.assertEqual((cliente.via_cruce, cliente.via_cruce_sector), ("10", "ESTE"))

    def test_oeste_no_se_confunde_con_este(self):
        self.crear(**{**NOMENCLATURA, "via_placa": "12 Oeste"})
        cliente = Cliente.objects.get()
        self.assertEqual((cliente.via_placa, cliente.via_placa_sector), ("12 Oeste", ""))

    def test_sector_contradictorio_no_se_guarda(self):
        respuesta = self.crear(**{**NOMENCLATURA, "via_placa": "44 Sur"}, via_placa_sector="ESTE")
        self.assertContains(respuesta, "distinto al del selector")
        self.assertFalse(Cliente.objects.exists())


class ClienteRapidoDireccionTests(TestCase):
    """«Crear cliente» desde el buscador, con «Agregar dirección» al programar un pedido."""

    @classmethod
    def setUpTestData(cls):
        cls.info = crear_usuario(Usuario.Rol.INFO)

    def setUp(self):
        self.client.force_login(self.info)  # solo puede crear clientes así

    def crear(self, **datos):
        return self.client.post(reverse("cliente_rapido"), {**NOMBRE, **datos})

    def test_con_direccion(self):
        self.assertEqual(self.crear(**NOMENCLATURA).status_code, 201)
        self.assertEqual(Cliente.objects.get().direccion, "Calle 10A Bis # 5-20, Local 2, Centro, Ibagué")

    def test_incompleta_no_crea(self):
        respuesta = self.crear(**{**NOMENCLATURA, "via_placa": ""})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("via_placa", respuesta.json()["errores"])
        self.assertFalse(Cliente.objects.exists())

    def test_sin_direccion(self):
        self.assertEqual(self.crear().status_code, 201)
        self.assertEqual(Cliente.objects.get().direccion, "")

    def test_solo_programar_pedido_ofrece_agregar_direccion(self):
        popup = self.client.get(reverse("pedido_programar"), HTTP_HX_REQUEST="true")
        self.assertContains(popup, "+ Agregar dirección")
        self.assertContains(popup, 'name="via_tipo"')
        for rotulo in ("Tipo de vía", "Barrio o vereda", "Municipio"):  # no el rótulo del buscador
            self.assertContains(popup, rotulo)
        self.client.force_login(crear_usuario(Usuario.Rol.GESTION))
        venta = self.client.get(reverse("venta_nueva"), HTTP_HX_REQUEST="true")
        self.assertContains(venta, "combobox__crear")
        self.assertNotContains(venta, "Agregar dirección")


class MigracionDireccionTests(TransactionTestCase):
    """0005: el «Sur» escrito pasa al selector y ningún texto libre se pierde."""

    ANTES = [("personas", "0004_direccion_por_campos")]

    def test_migra_las_direcciones(self):
        executor = MigrationExecutor(connection)
        ultimas = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(ultimas))
        executor.migrate(self.ANTES)
        # Las demás apps quedan al día (el usuario necesita sus campos actuales).
        estado = self.ANTES + [nodo for nodo in ultimas if nodo[0] != "personas"]
        apps = executor.loader.project_state(estado).apps
        usuario = apps.get_model("usuarios", "Usuario").objects.create(documento="900000001")
        ClienteViejo = apps.get_model("personas", "Cliente")
        por_campos = ClienteViejo.objects.create(
            **NOMBRE, creado_por=usuario, formato_direccion="NOMENCLATURA", via_tipo="CALLE",
            via_numero="15", via_cruce="10", via_placa="44 Sur", municipio="Ibagué", direccion_negocio="Texto viejo",
        )
        libre = ClienteViejo.objects.create(**NOMBRE, creado_por=usuario, direccion_negocio="Cra 5 # 10-20")

        largo = ClienteViejo.objects.create(**NOMBRE, creado_por=usuario, direccion_negocio="x" * 120)
        intacto = ClienteViejo.objects.create(**NOMBRE, creado_por=usuario)

        MigrationExecutor(connection).migrate(ultimas)

        self.assertEqual(Cliente.objects.get(pk=largo.pk).indicaciones, "x" * 120)
        for viejo in (intacto, libre):
            self.assertEqual(Cliente.objects.get(pk=viejo.pk).actualizado_en, viejo.actualizado_en)
        self.assertEqual(Cliente.objects.get(pk=por_campos.pk).direccion, "Calle 15 # 10-44 Sur, Ibagué")
        self.assertEqual(Cliente.objects.get(pk=libre.pk).direccion, "Cra 5 # 10-20, Ibagué")
