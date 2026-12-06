"""Datos raros en todos los formularios y filtros: el servidor nunca debe responder con error 500."""
from decimal import Decimal

from django.test.utils import override_settings
from django.urls import URLPattern, reverse
from django.utils import timezone

from . import urls as rutas
from .models import Abono, Alimento, Cliente, GastoOperativo, Lote, RegistroMortalidad, RegistroVacunacion, \
    TipoCubeta, Venta
from .test_integracion import BaseGalpon

RAROS = ['', 'abc', '-1', '0', '9' * 30, 'nan', '1e5', '<script>alert(1)</script>', '2026-13-45', '1.5', ' ']


@override_settings(DEBUG=False)
class SinErroresDelServidor(BaseGalpon):
    def setUp(self):
        super().setUp()
        hoy = timezone.localdate()
        self.producir(A=300)
        self.cliente = Cliente.objects.create(nombre='Cliente prueba')
        a = TipoCubeta.objects.get(nombre='A')
        lote = Lote.objects.create(nombre='Lote', etapa='iniciador', cantidad_inicial=50, fecha_ingreso=hoy)
        Venta.objects.create(fecha=hoy, cliente=self.cliente, tipo=a, cantidad_cubetas=1, cantidad_huevos=30,
                             precio_unitario=Decimal('12000'))
        Abono.objects.create(cliente=self.cliente, fecha=hoy, monto=Decimal('1000'))
        Alimento.objects.create(tipo='engorde', cantidad_bultos=5, kilos_por_bulto=40,
                                costo_unitario=Decimal('1000'), proveedor='P')
        GastoOperativo.objects.create(categoria='otro', descripcion='x', monto=Decimal('1'))
        RegistroMortalidad.objects.create(lote=lote, fecha=hoy, cantidad=1)
        RegistroVacunacion.objects.create(lote=lote, fecha_aplicacion=hoy, vacuna='newcastle', gallinas_vacunadas=10)
        self.client.raise_request_exception = False

    def urls(self):
        for p in rutas.urlpatterns:
            if isinstance(p, URLPattern) and 'eliminar' not in p.name:
                yield p.name, reverse(p.name, args=[1] * len(p.pattern.converters))

    def campos(self, url):
        """Nombres de los campos de los formularios de la página."""
        import re
        html = self.client.get(url).content.decode()
        return sorted(set(re.findall(r'name="([a-z_0-9]+)"', html)) - {'csrfmiddlewaretoken'})

    def test_formularios_con_datos_raros(self):
        for nombre, url in self.urls():
            if nombre == 'descargar_reporte_excel':
                continue
            nombres = self.campos(url)
            for valor in RAROS:
                with self.subTest(pagina=nombre, valor=valor):
                    r = self.client.post(url, {c: valor for c in nombres})
                    self.assertLess(r.status_code, 500, f'POST {url} con {valor!r}')

    def test_filtros_y_paginas_con_parametros_raros(self):
        parametros = ['page', 'q', 'clasificacion', 'anio', 'fecha_inicio', 'fecha_fin', 'fecha_desde',
                      'fecha_hasta', 'desde', 'hasta']
        for nombre, url in self.urls():
            for valor in RAROS + ['99999', '0001-01-01', '-5']:
                with self.subTest(pagina=nombre, valor=valor):
                    r = self.client.get(url, {p: valor for p in parametros})
                    self.assertLess(r.status_code, 500, f'GET {url} con {valor!r}')

    def test_html_se_escapa(self):
        Cliente.objects.create(nombre='<script>alert(1)</script>')
        r = self.client.get(reverse('registrar_cliente'))
        self.assertNotContains(r, '<script>alert(1)</script>')
        self.assertContains(r, '&lt;script&gt;')

    def test_excel_con_anio_fuera_de_rango_usa_el_actual(self):
        for anio in ('0', '-5', '99999', '9' * 30):
            with self.subTest(anio=anio):
                r = self.client.get(reverse('descargar_reporte_excel'), {'anio': anio})
                self.assertEqual(r.status_code, 200)
                self.assertIn(f'reporte_galpon_{timezone.localdate().year}.xlsx', r['Content-Disposition'])

    def test_cantidades_enormes_de_gallinas(self):
        enorme = '9' * 30
        r = self.client.post(reverse('registrar_gallinas_etapa'),
                             {'nombre': 'Grupo', 'etapa': 'engorde', 'cantidad': enorme}, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Lote.objects.filter(nombre='Grupo').exists())
        lote = Lote.objects.get(nombre='Lote')
        r = self.client.post(reverse('mover_lote_etapa'),
                             {'lote': lote.id, 'etapa': 'engorde', 'cantidad': enorme}, follow=True)
        self.assertEqual(r.status_code, 200)
        lote.refresh_from_db()
        self.assertEqual(lote.etapa, 'iniciador')

    def test_cliente_respeta_los_limites_de_la_base(self):
        url = reverse('registrar_cliente')
        self.assertContains(self.client.post(url, {'nombre': 'x' * 101, 'telefono': ''}), 'no puede pasar de 100')
        self.assertContains(self.client.post(url, {'nombre': 'Ana', 'telefono': '1' * 21}), 'no puede pasar de 20')
        self.assertFalse(Cliente.objects.filter(nombre='Ana').exists())
