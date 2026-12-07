"""Etapa 6 (auditoría final): un caso por cada error encontrado al revisar el código.

Cada prueba se escribió ANTES de la corrección y fallaba con el código anterior.
"""
import io
from decimal import Decimal

from django.contrib.auth.models import User
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .models import (Alimento, Cliente, GastoOperativo, Inventario, Lote, RegistroMortalidad, TipoCubeta,
                     Venta)
from .test_integracion import BaseGalpon


@override_settings(DEBUG=False)
class ErroresDeLaAuditoria(BaseGalpon):
    def setUp(self):
        super().setUp()
        self.client.raise_request_exception = False   # un error 500 se ve como respuesta, no como excepción
        self.lote = Lote.objects.create(nombre='Lote 1', etapa='iniciador', cantidad_inicial=10,
                                        fecha_ingreso=timezone.localdate())

    # --- Mortalidad: la validación de Jeffry se perdió en una fusión (commit 5259ab8) ---
    def test_mortalidad_no_permite_mas_muertes_que_aves_vivas(self):
        r = self.client.post(reverse('mortalidad_registrar'), {
            'lote': self.lote.pk, 'fecha': self.hoy, 'cantidad': 11, 'causa': 'calor'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'No puedes registrar más de 10 muertes')
        self.assertFalse(RegistroMortalidad.objects.exists())

    def test_mortalidad_editar_cuenta_las_muertes_del_propio_registro(self):
        registro = RegistroMortalidad.objects.create(lote=self.lote, fecha=timezone.localdate(), cantidad=8)
        datos = {'lote': self.lote.pk, 'fecha': self.hoy, 'causa': 'calor'}
        r = self.client.post(reverse('mortalidad_editar', args=[registro.pk]), {**datos, 'cantidad': 10})
        self.assertEqual(r.status_code, 302)   # 8 propias + 2 vivas = 10 posibles
        r = self.client.post(reverse('mortalidad_editar', args=[registro.pk]), {**datos, 'cantidad': 11})
        self.assertContains(r, 'No puedes registrar más de 10 muertes')
        registro.refresh_from_db()
        self.assertEqual(registro.cantidad, 10)

    # --- Inventario: guardar un tipo que todavía no existía daba error 500 ---
    def test_inventario_tipo_nuevo_se_crea(self):
        r = self.client.post(reverse('inventario'), {'tipo': 'vacuna', 'stock_actual': 5, 'stock_minimo': 2})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Inventario.objects.get(tipo='vacuna').stock_actual, 5)

    def test_inventario_alimento_nuevo_no_inventa_stock(self):
        r = self.client.post(reverse('inventario'), {'tipo': 'alimento', 'stock_actual': 99, 'stock_minimo': 3})
        self.assertEqual(r.status_code, 302)
        inv = Inventario.objects.get(tipo='alimento')
        self.assertEqual((inv.stock_actual, inv.stock_minimo), (0, 3))   # el stock de alimento es automático

    # --- Administración: buscar en Ventas daba error 500 ---
    def test_buscar_ventas_en_la_administracion(self):
        r = self.client.get('/admin/Galpon_Proyecto/venta/', {'q': 'ana'})
        self.assertEqual(r.status_code, 200)

    # --- Mover gallinas: dígitos que no son 0-9 ("²") daban error 500 ---
    def test_mover_lote_con_digitos_raros(self):
        r = self.client.post(reverse('mover_lote_etapa'), {'lote': self.lote.pk, 'etapa': 'engorde', 'cantidad': '²'})
        self.assertEqual(r.status_code, 302)
        self.lote.refresh_from_db()
        self.assertEqual(self.lote.etapa, 'iniciador')

    # --- Alimento: el tipo no se validaba (se guardaba cualquier texto y el stock lo ignoraba) ---
    def test_alimento_tipo_invalido(self):
        datos = {'tipo': 'inventado', 'cantidad_bultos': '2', 'kilos_por_bulto': '40', 'costo_unitario': '1000',
                 'proveedor': 'P'}
        r = self.client.post(reverse('registrar_alimento'), datos)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Alimento.objects.exists())

    def test_alimento_cantidad_gigante_y_proveedor_largo(self):
        base = {'tipo': 'engorde', 'kilos_por_bulto': '40', 'costo_unitario': '1000', 'proveedor': 'P'}
        for cambio in ({'cantidad_bultos': '9' * 25}, {'cantidad_bultos': '2', 'proveedor': 'x' * 151}):
            r = self.client.post(reverse('registrar_alimento'), {**base, **cambio})
            self.assertEqual(r.status_code, 200, cambio)
        self.assertFalse(Alimento.objects.exists())

    def test_alimento_conserva_kilos_fraccionarios_y_pesos_enteros(self):
        self.client.post(reverse('registrar_alimento'), {'tipo': 'engorde', 'cantidad_bultos': '3',
                                                         'kilos_por_bulto': '40,25', 'costo_unitario': '85.000',
                                                         'proveedor': 'P'})
        a = Alimento.objects.get()
        self.assertEqual((a.kilos_por_bulto, a.costo_unitario, a.costo_total), (Decimal('40.25'), 85000, 255000))

    # --- Gastos: la categoría no se validaba y la descripción no tenía límite ---
    def test_gasto_categoria_y_descripcion(self):
        for datos in ({'categoria': 'inventada', 'descripcion': 'x', 'monto': '100'},
                      {'categoria': 'otro', 'descripcion': 'x' * 201, 'monto': '100'}):
            r = self.client.post(reverse('registrar_gasto'), datos)
            self.assertEqual(r.status_code, 200, datos)
        self.assertFalse(GastoOperativo.objects.exists())

    # --- Excel: un nombre que empieza por "=" se convertía en fórmula ---
    def test_excel_no_ejecuta_formulas_de_los_datos(self):
        a = TipoCubeta.objects.get(nombre='A')
        self.producir(A=30)
        cliente = Cliente.objects.create(nombre='=HYPERLINK("http://ejemplo.invalid","clic")')
        Venta.objects.create(fecha=timezone.localdate(), cliente=cliente, tipo=a, cantidad_cubetas=1,
                             cantidad_huevos=30, precio_unitario=Decimal('1000'))
        GastoOperativo.objects.create(categoria='otro', descripcion='=1+1', monto=Decimal('5'))
        wb = load_workbook(io.BytesIO(self.client.get(reverse('descargar_reporte_excel')).content))
        celda = wb['Ventas'].cell(2, 2)
        self.assertEqual((celda.data_type, celda.value), ('s', cliente.nombre))
        self.assertEqual(wb['Gastos'].cell(2, 3).data_type, 's')


class SecretKeyAntigua(BaseGalpon):
    def test_aviso_si_se_usa_la_clave_publicada(self):
        from accounts.checks import revisar_configuracion
        from accounts import checks
        with override_settings(SECRET_KEY='django-insecure-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'):
            self.assertIn('accounts.W001', [m.id for m in revisar_configuracion(None)])
        with override_settings(SECRET_KEY='una-clave-larga-y-aleatoria-' + 'k' * 40):
            self.assertNotIn('accounts.W001', [m.id for m in revisar_configuracion(None)])
        self.assertTrue(checks.HUELLAS_PUBLICADAS)   # la huella de la clave antigua, nunca la clave


class LimiteRecuperacion(BaseGalpon):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        cache.clear()
        self.client.logout()
        User.objects.create_user('ana', 'ana@example.com', 'Clave-prueba-123')

    def test_solicitudes_repetidas_no_envian_mas_correos(self):
        from django.core import mail
        for _ in range(6):
            r = self.client.post(reverse('accounts:recuperar'), {'email': 'ana@example.com'})
            self.assertRedirects(r, reverse('accounts:recuperar_enviado'))   # misma respuesta siempre
        self.assertEqual(len(mail.outbox), 3)   # máximo 3 por correo cada hora


class SeguridadDeLosModulos(BaseGalpon):
    """Ataques comunes contra las pantallas del galpón (no solo contra el login)."""

    def setUp(self):
        super().setUp()
        self.normal = User.objects.create_user('normal', 'normal@example.com', 'Clave-prueba-123')

    def test_csrf_tambien_en_los_formularios_de_datos(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.admin)
        for nombre, datos in (('registrar_gasto', {'categoria': 'otro', 'descripcion': 'x', 'monto': '5'}),
                              ('registrar_cliente', {'nombre': 'Intruso'}),
                              ('precios_cubeta', {})):
            self.assertEqual(c.post(reverse(nombre), datos).status_code, 403, nombre)
        self.assertFalse(GastoOperativo.objects.exists())
        self.assertFalse(Cliente.objects.filter(nombre='Intruso').exists())

    def test_inyeccion_sql_en_busquedas_y_filtros(self):
        Cliente.objects.create(nombre='Ana')
        ataques = ["' OR 1=1 --", '"; DROP TABLE Galpon_Proyecto_cliente; --', "%' UNION SELECT password FROM auth_user --"]
        for texto in ataques:
            r = self.client.get(reverse('registrar_cliente'), {'q': texto})
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, '>Ana<')            # no "abre" la búsqueda a todos los clientes
            self.assertNotContains(r, 'pbkdf2')          # nunca aparecen contraseñas
            self.assertEqual(self.client.get(reverse('registrar_venta'), {'clasificacion': texto}).status_code, 200)
        self.assertTrue(Cliente.objects.filter(nombre='Ana').exists())

    def test_usuario_normal_no_entra_a_la_administracion(self):
        self.client.force_login(self.normal)
        r = self.client.get('/admin/auth/user/')
        self.assertEqual(r.status_code, 302)
        self.assertIn('/admin/login/', r['Location'])
        r = self.client.post(f'/admin/auth/user/{self.normal.pk}/change/', {'is_superuser': 'on'})
        self.normal.refresh_from_db()
        self.assertFalse(self.normal.is_superuser)

    def test_cuenta_desactivada_pierde_la_sesion_abierta(self):
        self.client.force_login(self.normal)
        self.assertEqual(self.client.get(reverse('registrar_venta')).status_code, 200)
        User.objects.filter(pk=self.normal.pk).update(is_active=False)
        r = self.client.get(reverse('registrar_venta'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r['Location'])

    def test_usuario_normal_no_elimina_gastos_por_url_directa(self):
        # Editar está permitido a todos (decisión del proyecto); eliminar no, ni por URL directa.
        self.client.force_login(self.normal)
        g = GastoOperativo.objects.create(categoria='otro', descripcion='x', monto=Decimal('5'))
        self.client.post(reverse('eliminar_gasto', args=[g.pk]))
        self.assertTrue(GastoOperativo.objects.filter(pk=g.pk).exists())


class ConsistenciaEntreModulos(BaseGalpon):
    """Una operación en un módulo debe verse igual en los demás."""

    def test_mover_gallinas_de_etapa_cambia_la_poblacion_del_consumo(self):
        from .models import poblacion_etapa
        lote = Lote.objects.create(nombre='L', etapa='iniciador', cantidad_inicial=100, fecha_ingreso=timezone.localdate())
        RegistroMortalidad.objects.create(lote=lote, fecha=timezone.localdate(), cantidad=10)
        r = self.client.post(reverse('mover_lote_etapa'), {'lote': lote.pk, 'etapa': 'engorde', 'cantidad': '30'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual((poblacion_etapa('iniciador'), poblacion_etapa('engorde')), (60, 30))   # total 90 = 100 - 10
        Alimento.objects.create(tipo='engorde', cantidad_bultos=5, kilos_por_bulto=40, costo_unitario=1, proveedor='P')
        datos = {'tipo_alimento': 'engorde', 'bultos_consumidos': '1', 'gallinas_alimentadas': '31'}
        r = self.client.post(reverse('registrar_consumo'), datos)
        self.assertContains(r, 'solo hay 30 gallinas vivas')

    def test_alimento_y_consumo_mantienen_el_inventario(self):
        lote = Lote.objects.create(nombre='L', etapa='engorde', cantidad_inicial=100, fecha_ingreso=timezone.localdate())
        a = Alimento.objects.create(tipo='engorde', cantidad_bultos=10, kilos_por_bulto=40, costo_unitario=1, proveedor='P')
        inv = lambda: Inventario.objects.get(tipo='alimento').stock_actual
        self.assertEqual(inv(), 10)
        self.client.post(reverse('registrar_consumo'), {'tipo_alimento': 'engorde', 'bultos_consumidos': '2.5',
                                                        'gallinas_alimentadas': '100'})
        self.assertEqual(inv(), Decimal('7.5'))
        self.client.post(reverse('eliminar_alimento', args=[a.pk]))
        self.assertEqual(inv(), 0)   # nunca negativo en el inventario general
        self.assertTrue(lote.pk)

    def test_abonos_y_ventas_cuadran_la_deuda(self):
        self.producir(A=300)
        a = TipoCubeta.objects.get(nombre='A')
        cliente = Cliente.objects.create(nombre='Ana')
        self.client.post(reverse('registrar_venta'), {'fecha': self.hoy, 'cliente': cliente.pk, 'tipo': a.pk,
                                                      'cantidad_cubetas': 4, 'precio_unitario': '12.500',
                                                      'pago_ahora': '20.000'})
        self.client.post(reverse('detalle_cliente', args=[cliente.pk]), {'monto': '10.000', 'fecha': self.hoy})
        self.assertEqual(cliente.deuda, Decimal('20000'))
        r = self.client.post(reverse('detalle_cliente', args=[cliente.pk]), {'monto': '20.001', 'fecha': self.hoy})
        self.assertContains(r, 'supera lo que debe')
        self.assertEqual(cliente.deuda, Decimal('20000'))


class MigracionesYReportes(BaseGalpon):
    def test_modelos_y_migraciones_coinciden(self):
        from django.core.management import call_command
        call_command('makemigrations', check=True, dry_run=True, verbosity=0)   # falla si falta una migración

    def test_excel_solo_incluye_el_anio_pedido(self):
        from datetime import date
        a = TipoCubeta.objects.get(nombre='A')
        self.producir(A=60)
        cliente = Cliente.objects.create(nombre='Ana')
        for fecha in (date(2025, 12, 31), timezone.localdate()):
            Venta.objects.create(fecha=fecha, cliente=cliente, tipo=a, cantidad_cubetas=1, cantidad_huevos=30,
                                 precio_unitario=Decimal('1000'))
        wb = load_workbook(io.BytesIO(self.client.get(reverse('descargar_reporte_excel'), {'anio': 2025}).content))
        self.assertEqual(wb['Reporte anual'].cell(17, 2).value, 1000)    # diciembre 2025
        self.assertEqual(wb['Ventas'].max_row, 2)                         # encabezado + 1 venta


class RendimientoConMuchosRegistros(BaseGalpon):
    """Con años de datos, las listas no cargan todo y el inventario no hace una consulta por lote."""

    def test_listas_paginadas_conservan_los_totales(self):
        from datetime import timedelta
        from .models import RegistroVacunacion
        lote = Lote.objects.create(nombre='L', etapa='iniciador', cantidad_inicial=1000,
                                   fecha_ingreso=timezone.localdate() - timedelta(days=100))
        hoy = timezone.localdate()
        RegistroMortalidad.objects.bulk_create(
            [RegistroMortalidad(lote=lote, fecha=hoy - timedelta(days=i), cantidad=1) for i in range(45)])
        RegistroVacunacion.objects.bulk_create(
            [RegistroVacunacion(lote=lote, fecha_aplicacion=hoy, vacuna='newcastle', gallinas_vacunadas=1)
             for _ in range(25)])
        r = self.client.get(reverse('mortalidad_lista'))
        self.assertEqual(len(r.context['registros']), 20)
        self.assertEqual((r.context['total_cantidad'], r.context['total_registros']), (45, 45))   # totales de todo
        self.assertContains(r, 'Total 45 resultados')
        r = self.client.get(reverse('mortalidad_lista'), {'page': 3})
        self.assertEqual(len(r.context['registros']), 5)
        r = self.client.get(reverse('vacunacion_lista'), {'page': 2})
        self.assertEqual((len(r.context['registros']), r.context['total_vacunadas_global']), (5, 25))

    def test_lista_corta_se_ve_igual_que_antes(self):
        r = self.client.get(reverse('mortalidad_lista'))
        self.assertNotContains(r, 'paginacion-caja')   # sin barra de páginas si cabe en una sola

    def test_inventario_no_hace_una_consulta_por_lote(self):
        hoy = timezone.localdate()
        def consultas():
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as q:
                self.assertEqual(self.client.get(reverse('inventario')).status_code, 200)
            # la sesión se renueva como máximo cada 30 s (3 consultas): no depende de los lotes
            return len([x for x in q.captured_queries if 'django_session' not in x['sql'] and 'SAVEPOINT' not in x['sql']])
        Lote.objects.create(nombre='L0', etapa='engorde', cantidad_inicial=10, fecha_ingreso=hoy)
        pocas = consultas()
        total_inicial = self.client.get(reverse('inventario')).context['total_gallinas']   # incluye el lote de la migración
        for i in range(30):
            lote = Lote.objects.create(nombre=f'L{i + 1}', etapa='engorde', cantidad_inicial=10, fecha_ingreso=hoy)
            RegistroMortalidad.objects.create(lote=lote, fecha=hoy, cantidad=2)
        self.assertEqual(consultas(), pocas)
        r = self.client.get(reverse('inventario'))
        self.assertEqual(r.context['total_gallinas'], total_inicial + 30 * 8)
