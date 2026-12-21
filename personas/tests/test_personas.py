from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from core.tests.utils import crear_usuario
from personas.models import Cliente, Empleado
from usuarios.models import Usuario

R = Usuario.Rol

DATOS_EMPLEADO = {
    "primer_nombre": "Ana",
    "segundo_nombre": "",
    "primer_apellido": "Prueba",
    "segundo_apellido": "",
    "celular": "300 000 0000",
    "fecha_nacimiento": "",
    "porcentaje_ganancia": "25",
}


class EmpleadoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario(R.ADMIN)
        cls.gestion = crear_usuario(R.GESTION)
        cls.info = crear_usuario(R.INFO)

    def crear(self, **campos):
        datos = {"primer_nombre": "Luis", "primer_apellido": "Prueba", "celular": "300", "porcentaje_ganancia": Decimal("20")}
        empleado = Empleado(**{**datos, **campos})
        empleado.registrar_autor(self.admin)
        empleado.save()
        return empleado

    def test_nombre_completo_e_iniciales(self):
        empleado = self.crear(primer_nombre="Juan", segundo_nombre="Carlos", primer_apellido="Gómez")
        self.assertEqual(empleado.nombre_completo, "Juan Carlos Gómez")
        self.assertEqual(empleado.iniciales, "JC")
        self.assertEqual(self.crear(primer_nombre="Carlos", primer_apellido="Ruiz").iniciales, "CR")

    def test_admin_fija_el_porcentaje(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("empleados"), {**DATOS_EMPLEADO, "fecha_nacimiento": "1990-05-04"})
        empleado = Empleado.objects.get()
        self.assertEqual(empleado.porcentaje_ganancia, Decimal("25"))
        self.assertEqual(empleado.fecha_nacimiento, date(1990, 5, 4))
        self.assertEqual(empleado.creado_por, self.admin)

    def test_gestion_escribe_el_porcentaje_al_crear(self):
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("empleados"), {**DATOS_EMPLEADO, "porcentaje_ganancia": "18.5"})
        self.assertRedirects(respuesta, reverse("empleados"))
        empleado = Empleado.objects.get()
        self.assertEqual(empleado.porcentaje_ganancia, Decimal("18.5"))
        self.assertEqual(empleado.creado_por, self.gestion)

    def test_porcentaje_obligatorio_al_crear(self):
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("empleados"), {**DATOS_EMPLEADO, "porcentaje_ganancia": ""})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Empleado.objects.exists())

    def test_admin_cambia_el_porcentaje_de_un_empleado_creado(self):
        empleado = self.crear(porcentaje_ganancia=Decimal("15"))
        self.client.force_login(self.admin)
        self.client.post(reverse("empleado_editar", args=[empleado.pk]), {**DATOS_EMPLEADO, "porcentaje_ganancia": "22"})
        empleado.refresh_from_db()
        self.assertEqual(empleado.porcentaje_ganancia, Decimal("22"))

    def test_gestion_edita_datos_sin_cambiar_el_porcentaje(self):
        empleado = self.crear(porcentaje_ganancia=Decimal("15"))
        self.client.force_login(self.gestion)
        self.client.post(
            reverse("empleado_editar", args=[empleado.pk]),
            {**DATOS_EMPLEADO, "celular": "311 111 1111", "porcentaje_ganancia": "50"},
        )
        empleado.refresh_from_db()
        self.assertEqual(empleado.celular, "311 111 1111")
        self.assertEqual(empleado.porcentaje_ganancia, Decimal("15"))
        self.assertEqual(empleado.actualizado_por, self.gestion)

    def test_porcentaje_fuera_de_rango(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(reverse("empleados"), {**DATOS_EMPLEADO, "porcentaje_ganancia": "120"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Empleado.objects.exists())

    def test_solo_admins_eliminan(self):
        empleado = self.crear()
        self.client.force_login(self.gestion)
        self.assertEqual(self.client.post(reverse("empleado_eliminar", args=[empleado.pk])).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(reverse("empleado_eliminar", args=[empleado.pk]))
        empleado.refresh_from_db()
        self.assertFalse(empleado.activo)

    def test_lista_muestra_quien_lo_registro(self):
        self.crear()
        self.client.force_login(self.gestion)
        self.assertContains(self.client.get(reverse("empleados")), f"Registrado por {self.admin.firma}")

    def test_buscar_empleados(self):
        self.crear(primer_nombre="Juan", segundo_nombre="Carlos", primer_apellido="Gómez")
        self.crear(primer_nombre="Carlos", primer_apellido="Rodríguez")
        self.crear(primer_nombre="Pedro", primer_apellido="Pérez")
        self.client.force_login(self.gestion)
        textos = lambda q: [r["texto"] for r in self.client.get(reverse("buscar_empleados"), {"q": q}).json()["resultados"]]
        self.assertEqual(textos("car"), ["Juan Carlos Gómez", "Carlos Rodríguez"])
        self.assertEqual(textos("juan gomez"), ["Juan Carlos Gómez"])
        self.assertEqual(textos("RODRIGUEZ"), ["Carlos Rodríguez"])

    def test_apodo_opcional_al_crear_y_editar(self):
        self.client.force_login(self.gestion)
        self.client.post(reverse("empleados"), DATOS_EMPLEADO)
        empleado = Empleado.objects.get()
        self.assertEqual(empleado.apodo, "")
        self.assertEqual(empleado.nombre_con_apodo, "Ana Prueba")
        self.client.post(reverse("empleado_editar", args=[empleado.pk]), {**DATOS_EMPLEADO, "apodo": "  La   Flaca "})
        empleado.refresh_from_db()
        self.assertEqual(empleado.apodo, "La Flaca")
        self.assertEqual(empleado.nombre_con_apodo, "Ana Prueba (La Flaca)")

    def test_buscar_empleados_por_apodo(self):
        self.crear(primer_nombre="Carlos", primer_apellido="Rodríguez", apodo="Memín")
        self.crear(primer_nombre="Pedro", primer_apellido="Pérez")
        self.client.force_login(self.gestion)
        buscar = lambda q: self.client.get(reverse("buscar_empleados"), {"q": q}).json()["resultados"]
        textos = lambda q: [r["texto"] for r in buscar(q)]
        self.assertEqual(textos("memin"), ["Carlos Rodríguez"])  # sin tilde
        self.assertEqual(textos("MEMÍN"), ["Carlos Rodríguez"])
        self.assertEqual(textos("carlos"), ["Carlos Rodríguez"])
        self.assertEqual(textos("memin rodriguez"), ["Carlos Rodríguez"])  # apodo y apellido en la misma caja
        self.assertEqual(textos("memin perez"), [])
        self.assertEqual(buscar("memin")[0]["apodo"], "Memín")
        self.assertEqual(buscar("pedro")[0]["apodo"], "")

    def test_lista_filtra_y_muestra_el_apodo(self):
        self.crear(primer_nombre="Carlos", primer_apellido="Rodríguez", apodo="Memín")
        self.crear(primer_nombre="Pedro", primer_apellido="Pérez")
        self.client.force_login(self.gestion)
        pagina = self.client.get(reverse("empleados"), {"q": "memin"})
        self.assertContains(pagina, "Carlos Rodríguez")
        self.assertContains(pagina, "pastilla--apodo")
        self.assertNotContains(pagina, "Pedro Pérez")

    def test_buscar_empleados_sin_detalle(self):
        self.crear()
        self.client.force_login(self.admin)
        url = reverse("buscar_empleados")
        self.assertEqual(self.client.get(url, {"q": "luis"}).json()["resultados"][0]["detalle"], "20%")
        self.assertEqual(self.client.get(url, {"q": "luis", "detalle": "0"}).json()["resultados"][0]["detalle"], "")

    def test_info_busca_empleados_sin_ver_porcentaje(self):
        self.crear()
        self.client.force_login(self.info)
        resultado = self.client.get(reverse("buscar_empleados"), {"q": "luis"}).json()["resultados"][0]
        self.assertEqual(resultado["detalle"], "")


class ClienteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gestion = crear_usuario(R.GESTION)
        cls.info = crear_usuario(R.INFO)

    def test_gestion_crea_y_edita(self):
        self.client.force_login(self.gestion)
        datos = {"primer_nombre": "Marta", "primer_apellido": "Prueba", "nombre_negocio": "Tienda Ejemplo"}
        self.client.post(reverse("clientes"), datos)
        cliente = Cliente.objects.get()
        self.assertEqual(cliente.creado_por, self.gestion)
        self.client.post(reverse("cliente_editar", args=[cliente.pk]), {**datos, "telefono": "310"})
        cliente.refresh_from_db()
        self.assertEqual(cliente.telefono, "310")

    def test_gestion_no_elimina(self):
        cliente = Cliente(primer_nombre="A", primer_apellido="B")
        cliente.registrar_autor(self.gestion)
        cliente.save()
        self.client.force_login(self.gestion)
        self.assertEqual(self.client.post(reverse("cliente_eliminar", args=[cliente.pk])).status_code, 403)

    def test_buscar_por_negocio(self):
        cliente = Cliente(primer_nombre="Marta", primer_apellido="Díaz", nombre_negocio="Tienda La Esquina")
        cliente.registrar_autor(self.gestion)
        cliente.save()
        self.client.force_login(self.info)  # Info busca clientes al programar un pedido
        resultados = self.client.get(reverse("buscar_clientes"), {"q": "esquina"}).json()["resultados"]
        self.assertEqual(resultados[0]["texto"], "Marta Díaz")
        self.assertIn("Tienda La Esquina", resultados[0]["detalle"])

    def test_crear_cliente_rapido(self):
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("cliente_rapido"), {"primer_nombre": "Tienda", "primer_apellido": "Nueva"})
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["texto"], "Tienda Nueva")
        self.assertEqual(Cliente.objects.get().creado_por, self.gestion)

    def test_crear_cliente_rapido_con_negocio(self):
        self.client.force_login(self.gestion)
        datos = {"primer_nombre": "Rosa", "primer_apellido": "Prueba", "telefono": "310", "nombre_negocio": "Tienda Nueva"}
        respuesta = self.client.post(reverse("cliente_rapido"), datos)
        self.assertEqual(respuesta.status_code, 201)
        self.assertIn("Tienda Nueva", respuesta.json()["detalle"])
        self.assertEqual(Cliente.objects.get().nombre_negocio, "Tienda Nueva")

    def test_crear_cliente_rapido_valida(self):
        self.client.force_login(self.gestion)
        respuesta = self.client.post(reverse("cliente_rapido"), {"primer_nombre": "Solo nombre"})
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("primer_apellido", respuesta.json()["errores"])

    def test_info_crea_clientes_solo_con_la_creacion_rapida(self):
        self.client.force_login(self.info)
        respuesta = self.client.post(reverse("cliente_rapido"), {"primer_nombre": "A", "primer_apellido": "B"})
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(self.client.get(reverse("clientes")).status_code, 403)
        self.assertEqual(self.client.post(reverse("clientes"), {"primer_nombre": "C", "primer_apellido": "D"}).status_code, 403)
