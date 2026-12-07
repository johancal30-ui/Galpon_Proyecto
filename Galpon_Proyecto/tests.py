from datetime import date, datetime, timezone as utc_timezone
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from .models import Alimento, Cliente, GastoOperativo, Lote, RegistroConsumo
from .models import RegistroProduccion, RegistroVacunacion, TipoCubeta, Venta


class RentabilidadTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user(username='operador'))
        self.url = reverse('reporte_rentabilidad')
        self.hoy = timezone.localdate()
        self.tipo = TipoCubeta.objects.get(nombre='A')

    def test_concilia_ventas_compras_gastos_y_excel(self):
        cliente = Cliente.objects.create(nombre='Cliente')
        Venta.objects.create(fecha=self.hoy, cliente=cliente, tipo=self.tipo, cantidad_huevos=90,
                             cantidad_cubetas=3, precio_unitario=Decimal('1000.25'))
        Venta.objects.create(fecha=self.hoy.replace(year=self.hoy.year - 1, day=1),
                             cliente=cliente, tipo=self.tipo, cantidad_huevos=30,
                             cantidad_cubetas=1, precio_unitario=Decimal('5000.00'))
        compra = Alimento.objects.create(tipo='iniciador', cantidad_bultos=2,
                                        costo_unitario=Decimal('1000.25'), proveedor='Proveedor')
        gasto = GastoOperativo.objects.create(categoria='transporte', descripcion='Flete',
                                             monto='500.10')
        Alimento.objects.filter(pk=compra.pk).update(fecha=self.hoy)
        GastoOperativo.objects.filter(pk=gasto.pk).update(fecha=self.hoy)
        RegistroProduccion.objects.create(fecha=self.hoy, cantidad_huevos=100,
                                          cantidad_huevos_rotos=2, cantidad_cubetas=3)
        RegistroConsumo.objects.create(fecha=self.hoy, poblacion_gallinas=100,
                                       bultos_consumidos='1.25')
        lote = Lote.objects.create(nombre='Lote', fecha_ingreso=self.hoy, cantidad_inicial=100)
        RegistroVacunacion.objects.create(lote=lote, fecha_aplicacion=self.hoy,
                                          vacuna='newcastle', gallinas_vacunadas=10)

        reporte = self.client.get(self.url, {'fecha_inicio': self.hoy, 'fecha_fin': self.hoy})
        self.assertEqual(reporte.context['margen'], '500')
        self.assertEqual(reporte.context['total_insumos'], '2.501')
        self.assertEqual(reporte.context['bultos_consumidos'], '1,25')
        self.assertEqual(reporte.context['huevos_rotos'], 2)
        self.assertEqual(reporte.context['dosis_vacunas'], 10)

        descarga = self.client.get(reverse('descargar_reporte_excel'), {'anio': self.hoy.year})
        excel = load_workbook(BytesIO(descarga.content))
        hoja = excel['Reporte anual']
        fila = self.hoy.month + 5
        self.assertEqual(hoja[f'B{fila}'].value, 3001)
        self.assertEqual(hoja[f'C{fila}'].value, 2501)
        self.assertEqual(excel['Compras de alimento']['E2'].value, 2001)

        gasto.delete()
        actualizado = self.client.get(self.url, {'fecha_inicio': self.hoy, 'fecha_fin': self.hoy})
        self.assertEqual(actualizado.context['margen'], '1.000')
        Venta.objects.filter(fecha=self.hoy).delete()
        perdida = self.client.get(self.url, {'fecha_inicio': self.hoy, 'fecha_fin': self.hoy})
        self.assertEqual(perdida.context['margen'], '-2.001')
        self.assertFalse(perdida.context['es_rentable'])

    def test_fechas_y_equilibrio(self):
        for filtros in [
            {'fecha_inicio': self.hoy},
            {'fecha_inicio': 'fecha-invalida', 'fecha_fin': self.hoy},
            {'fecha_inicio': '9999-12-31', 'fecha_fin': self.hoy},
        ]:
            with self.subTest(filtros=filtros):
                self.assertTrue(self.client.get(self.url, filtros).context['error_fechas'])
        reporte = self.client.get(self.url, {'fecha_inicio': self.hoy, 'fecha_fin': self.hoy})
        self.assertTrue(reporte.context['equilibrio'])
        self.assertEqual(reporte.context['margen'], '0')

    def test_rango_incluye_ambos_extremos_y_excel_respeta_el_anio(self):
        cliente = Cliente.objects.create(nombre='Cliente')
        for fecha, importe in [
            (date(2025, 12, 30), '9000'),
            (date(2025, 12, 31), '1000'),
            (date(2026, 1, 1), '2000'),
            (date(2026, 1, 2), '9000'),
        ]:
            Venta.objects.create(fecha=fecha, cliente=cliente, tipo=self.tipo, cantidad_huevos=30,
                                 cantidad_cubetas=1, precio_unitario=Decimal(importe))
        reporte = self.client.get(self.url, {'fecha_inicio': '2025-12-31', 'fecha_fin': '2026-01-01'})
        self.assertEqual(reporte.context['ingresos_ventas'], '3.000')

        descarga = self.client.get(reverse('descargar_reporte_excel'), {'anio': 2025})
        hoja = load_workbook(BytesIO(descarga.content))['Reporte anual']
        self.assertEqual(hoja['B17'].value, 10000)
        self.assertIsNone(hoja['B6'].value)

    @timezone.override('America/Bogota')
    @patch('django.utils.timezone.now', return_value=datetime(2026, 1, 1, 2, tzinfo=utc_timezone.utc))
    def test_compras_y_gastos_usan_dia_local(self, _ahora):
        compra = Alimento.objects.create(tipo='iniciador', cantidad_bultos=1,
                                         costo_unitario=Decimal('1000'), proveedor='Proveedor')
        gasto = GastoOperativo.objects.create(categoria='transporte', descripcion='Flete', monto=500)
        consumo = RegistroConsumo.objects.create(poblacion_gallinas=100, bultos_consumidos='1.25')
        self.assertEqual(compra.fecha, date(2025, 12, 31))
        self.assertEqual(gasto.fecha, date(2025, 12, 31))
        self.assertEqual(consumo.fecha, date(2025, 12, 31))

    def test_registro_y_edicion_de_importes_en_pesos_enteros(self):
        datos = {'tipo': 'iniciador', 'cantidad_bultos': 2, 'kilos_por_bulto': '40.25',
                 'costo_unitario': '1.234', 'proveedor': 'Proveedor'}
        invalido = self.client.post(reverse('registrar_alimento'), {**datos, 'costo_unitario': '1.234,56'})
        self.assertIn('pesos colombianos enteros', invalido.context['error_manual'])
        self.assertRedirects(self.client.post(reverse('registrar_alimento'), datos),
                             reverse('registrar_alimento'), fetch_redirect_response=False)
        compra = Alimento.objects.get()
        self.assertEqual(compra.costo_total, 2468)
        self.assertEqual(compra.kilos_por_bulto, Decimal('40.25'))
        self.client.post(reverse('editar_alimento', args=[compra.pk]),
                         {**datos, 'costo_unitario': '1235'})
        compra.refresh_from_db()
        self.assertEqual(compra.costo_total, 2470)

        datos = {'categoria': 'transporte', 'descripcion': 'Flete', 'monto': '1.234'}
        self.client.post(reverse('registrar_gasto'), datos)
        gasto = GastoOperativo.objects.get()
        self.assertEqual(gasto.monto, 1234)
        invalido = self.client.post(reverse('editar_gasto', args=[gasto.pk]), {**datos, 'monto': '1234.57'})
        self.assertIn('pesos colombianos enteros', invalido.context['error_manual'])
        self.client.post(reverse('editar_gasto', args=[gasto.pk]), {**datos, 'monto': '1235'})
        gasto.refresh_from_db()
        self.assertEqual(gasto.monto, 1235)
