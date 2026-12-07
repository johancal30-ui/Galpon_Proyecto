"""
Pruebas de integración del galpón (rama integracion).

Corren con:  python manage.py test
Usan una base de datos temporal que Django crea y borra: nunca tocan db.sqlite3.
No contienen credenciales reales (usuarios y correos son ficticios, dominio example.com).
"""
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    Abono, Alimento, Cliente, ControlStockHuevos, GastoOperativo, Inventario, Lote,
    RegistroConsumo, RegistroMortalidad, RegistroProduccion, RegistroVacunacion,
    TipoCubeta, Venta,
)
from .stock_huevos import stock_cubetas_por_tipo


class BaseGalpon(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin_prueba', 'admin@example.com', 'Clave-prueba-123')
        self.client.force_login(self.admin)
        self.hoy = timezone.localdate().isoformat()

    def producir(self, **huevos_por_tipo):
        """Registra producción por la vista real: producir(A=300) = 10 cubetas A."""
        datos = {'fecha': self.hoy, 'cantidad_huevos_rotos': '0'}
        for nombre, huevos in huevos_por_tipo.items():
            datos[f'huevos_{TipoCubeta.objects.get(nombre=nombre).id}'] = str(huevos)
        r = self.client.post(reverse('registrar_produccion'), datos)
        self.assertEqual(r.status_code, 302)


class Ventas(BaseGalpon):
    def setUp(self):
        super().setUp()
        self.A = TipoCubeta.objects.get(nombre='A')
        self.AA = TipoCubeta.objects.get(nombre='AA')
        self.sin_clasificar = TipoCubeta.objects.get(nombre='Sin clasificar')
        self.cliente = Cliente.objects.create(nombre='Cliente prueba')
        self.producir(A=300)  # 10 cubetas A

    def vender(self, **extra):
        datos = {'fecha': self.hoy, 'cliente': self.cliente.id, 'tipo': self.A.id,
                 'cantidad_cubetas': '3', 'precio_unitario': '12000', 'pago_ahora': ''}
        datos.update(extra)
        return self.client.post(reverse('registrar_venta'), datos)

    def test_tipos_iniciales_y_bloqueo(self):
        vigentes = list(TipoCubeta.objects.filter(activo=True).values_list('nombre', flat=True))
        self.assertEqual(vigentes, ['A', 'AA', 'AAA', 'Jumbo'])
        self.assertTrue(ControlStockHuevos.objects.filter(pk=1).exists())

    def test_registrar_venta_total_pago_y_clasificacion(self):
        r = self.vender(pago_ahora='10000')
        self.assertEqual(r.status_code, 302, r.content[:500])
        v = Venta.objects.get()
        self.assertEqual((v.tipo, v.cantidad_cubetas, v.cantidad_huevos), (self.A, 3, 90))
        self.assertEqual(v.total, Decimal('36000'))          # total = cantidad x precio
        self.assertEqual(v.clasificacion, 'A')               # la clasificación sale del tipo
        self.assertEqual(v.registrado_por, self.admin)
        self.assertEqual(Abono.objects.get().monto, Decimal('10000'))
        self.assertEqual(stock_cubetas_por_tipo()[self.A.id], 7)

    def test_clasificacion_es_obligatoria(self):
        r = self.vender(tipo='')
        self.assertContains(r, 'Debes elegir la clasificación')
        self.assertFalse(Venta.objects.exists())

    def test_venta_nueva_no_acepta_sin_clasificar(self):
        r = self.vender(tipo=self.sin_clasificar.id)
        self.assertContains(r, 'Elige una clasificación vigente: A, AA, AAA, Jumbo.')
        self.assertFalse(Venta.objects.exists())

    def test_sin_stock_pago_excesivo_y_fecha_futura(self):
        self.assertContains(self.vender(tipo=self.AA.id), 'Stock insuficiente de cubetas AA')
        self.assertContains(self.vender(cantidad_cubetas='11'), 'Stock insuficiente de cubetas A')
        self.assertContains(self.vender(pago_ahora='999999'), 'no puede ser mayor al total')
        self.assertContains(self.vender(fecha='2999-01-01'), 'La fecha no puede ser futura.')
        self.assertFalse(Venta.objects.exists())

    def test_precio_especial_se_respeta(self):
        self.assertEqual(self.vender(precio_unitario='10.500').status_code, 302)
        v = Venta.objects.get()
        self.assertEqual((v.precio_unitario, v.total), (Decimal('10500'), Decimal('31500')))

    def test_precio_de_lista_viene_de_la_pagina_de_precios(self):
        datos = {f'precio_{t.id}': str(int(t.precio)) for t in TipoCubeta.objects.filter(activo=True)}
        datos[f'precio_{self.A.id}'] = '12.345'
        self.assertEqual(self.client.post(reverse('precios_cubeta'), datos).status_code, 302)
        r = self.client.get(reverse('registrar_venta'))
        self.assertContains(r, f'<option value="{self.A.id}" data-precio="12345"')

    def test_editar_venta_y_stock(self):
        self.vender()
        v = Venta.objects.get()
        url = reverse('editar_venta', args=[v.id])
        g = self.client.get(url)
        self.assertContains(g, f'name="cliente" id="cliente_id" value="{self.cliente.id}"')
        self.assertContains(g, f'<option value="{self.A.id}" data-precio="12000" selected>')
        base = {'fecha': self.hoy, 'cliente': self.cliente.id, 'tipo': self.A.id, 'precio_unitario': '12000'}
        self.assertEqual(self.client.post(url, {**base, 'cantidad_cubetas': '10'}).status_code, 302)
        v.refresh_from_db()
        self.assertEqual((v.cantidad_cubetas, v.cantidad_huevos, v.total), (10, 300, Decimal('120000')))
        self.assertEqual(stock_cubetas_por_tipo()[self.A.id], 0)
        self.assertContains(self.client.post(url, {**base, 'cantidad_cubetas': '11'}), 'Stock insuficiente de cubetas A')
        self.assertContains(self.client.post(url, {**base, 'tipo': self.AA.id, 'cantidad_cubetas': '1'}),
                            'Stock insuficiente de cubetas AA')
        self.assertEqual(Abono.objects.count(), 0)  # editar no crea abonos

    def test_eliminar_venta_devuelve_el_stock(self):
        self.vender()
        v = Venta.objects.get()
        self.assertEqual(stock_cubetas_por_tipo()[self.A.id], 7)
        self.assertEqual(self.client.post(reverse('eliminar_venta', args=[v.id])).status_code, 302)
        self.assertFalse(Venta.objects.exists())
        self.assertEqual(stock_cubetas_por_tipo()[self.A.id], 10)

    def test_venta_antigua_conserva_su_historial_al_editarla(self):
        # Venta antigua: tipo "Sin clasificar" con una clasificación histórica y precio original
        producido = RegistroProduccion.objects.get()
        producido.detalles.create(tipo=self.sin_clasificar, huevos=150, cubetas=5)
        vieja = Venta.objects.create(cliente=self.cliente, tipo=self.sin_clasificar, clasificacion='AA',
                                     cantidad_cubetas=2, cantidad_huevos=60, precio_unitario=Decimal('8000'))
        url = reverse('editar_venta', args=[vieja.id])
        self.assertContains(self.client.get(url), 'Sin clasificar')
        r = self.client.post(url, {'fecha': vieja.fecha.isoformat(), 'cliente': self.cliente.id,
                                   'tipo': self.sin_clasificar.id, 'cantidad_cubetas': '2', 'precio_unitario': '8000'})
        self.assertEqual(r.status_code, 302, r.content[:600])
        vieja.refresh_from_db()
        self.assertEqual((vieja.tipo, vieja.clasificacion, vieja.precio_unitario),
                         (self.sin_clasificar, 'AA', Decimal('8000')))

    def test_excel_incluye_alimento_en_gastos_y_coincide_con_rentabilidad(self):
        import io
        from openpyxl import load_workbook
        self.assertEqual(self.vender().status_code, 302)                       # venta de $36.000
        GastoOperativo.objects.create(categoria='transporte', descripcion='Flete', monto=Decimal('5000'))
        Alimento.objects.create(tipo='engorde', cantidad_bultos=2, kilos_por_bulto=40,
                                costo_unitario=Decimal('10000'), proveedor='Proveedor prueba')  # $20.000
        hoy = timezone.localdate()
        r = self.client.get(reverse('descargar_reporte_excel'), {'anio': hoy.year})
        wb = load_workbook(io.BytesIO(r.content))
        ws = wb['Reporte anual']
        fila = 5 + hoy.month
        ventas, gastos = ws.cell(fila, 2).value, ws.cell(fila, 3).value
        self.assertEqual((ventas, gastos), (36000, 25000))                    # gasto + alimento, una sola vez
        # La hoja Gastos lista las dos cosas y suma lo mismo
        detalle = [f[3] for f in wb['Gastos'].iter_rows(min_row=2, values_only=True)]
        self.assertEqual(sorted(detalle), [5000, 20000])
        # Utilidad del Excel (ventas - gastos) = margen del reporte de rentabilidad del mismo mes
        inicio = hoy.replace(day=1).isoformat()
        rr = self.client.get(reverse('reporte_rentabilidad'), {'fecha_inicio': inicio, 'fecha_fin': hoy.isoformat()})
        self.assertEqual(int(rr.context['margen'].replace('.', '')), ventas - gastos)
        self.assertEqual(int(rr.context['total_insumos'].replace('.', '')), gastos)

    def test_eliminar_venta_elimina_su_pago_y_nada_mas(self):
        manual = Abono.objects.create(cliente=self.cliente, fecha=timezone.localdate(), monto=Decimal('5000'),
                                      nota='Abono manual')
        self.vender(pago_ahora='36.000')
        venta = Venta.objects.get()
        pago = Abono.objects.get(nota__startswith='Pago al momento')
        r = self.client.get(reverse('eliminar_venta', args=[venta.pk]))
        self.assertContains(r, 'Pago registrado con la venta:</strong> $36.000 (también se eliminará)')
        r = self.client.post(reverse('eliminar_venta', args=[venta.pk]), follow=True)
        self.assertContains(r, 'Venta eliminada junto con su pago de $36.000.')
        self.assertFalse(Abono.objects.filter(pk=pago.pk).exists())
        self.assertTrue(Abono.objects.filter(pk=manual.pk).exists())        # el abono manual no se toca
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.total_pagado, Decimal('5000'))

    def test_con_stock_negativo_se_puede_corregir_la_fecha_pero_no_vender_mas(self):
        # Como en la base real: ventas antiguas "Sin clasificar" que superan lo producido (-3)
        reg = RegistroProduccion.objects.create(fecha='2026-11-20', cantidad_huevos=150, cantidad_cubetas=5)
        from .models import ProduccionTipo
        ProduccionTipo.objects.create(registro=reg, tipo=self.sin_clasificar, huevos=150, cubetas=5)
        ventas = [Venta.objects.create(fecha='2026-11-21', cliente=self.cliente, tipo=self.sin_clasificar,
                                       cantidad_cubetas=4, cantidad_huevos=120, precio_unitario=Decimal('12000'))
                  for _ in range(2)]
        self.assertEqual(stock_cubetas_por_tipo()[self.sin_clasificar.id], -3)
        datos = {'fecha': '2026-11-22', 'cliente': self.cliente.id, 'tipo': self.sin_clasificar.id,
                 'cantidad_cubetas': '4', 'precio_unitario': '12000'}
        url = reverse('editar_venta', args=[ventas[0].pk])
        self.assertEqual(self.client.post(url, datos).status_code, 302)        # corregir la fecha: sí
        ventas[0].refresh_from_db()
        self.assertEqual(str(ventas[0].fecha), '2026-11-22')
        self.assertContains(self.client.post(url, {**datos, 'cantidad_cubetas': '5'}), 'Stock insuficiente')
        self.assertEqual(self.client.post(url, {**datos, 'cantidad_cubetas': '3'}).status_code, 302)  # bajar: sí
        self.assertEqual(stock_cubetas_por_tipo()[self.sin_clasificar.id], -2)
        # Pasarla a un tipo sin stock suficiente: no
        self.assertContains(self.client.post(url, {**datos, 'tipo': self.AA.id}), 'Stock insuficiente')

    def test_eliminar_venta_sin_pago(self):
        self.vender()
        venta = Venta.objects.get()
        self.assertNotContains(self.client.get(reverse('eliminar_venta', args=[venta.pk])), 'Pago registrado')
        r = self.client.post(reverse('eliminar_venta', args=[venta.pk]), follow=True)
        self.assertContains(r, 'Venta eliminada.')

    def test_filtro_por_clasificacion(self):
        self.producir(AA=300)
        self.vender()
        self.vender(tipo=self.AA.id, precio_unitario='13000')
        Venta.objects.create(cliente=self.cliente, tipo=self.sin_clasificar, cantidad_cubetas=1,
                             cantidad_huevos=30, precio_unitario=Decimal('9000'))
        url = reverse('registrar_venta')
        todas = self.client.get(url)
        self.assertEqual(todas.context['ventas'].paginator.count, 3)
        for valor, esperado in (('A', 1), ('AA', 1), ('AAA', 0), ('sin_clasificar', 1)):
            with self.subTest(filtro=valor):
                r = self.client.get(url, {'clasificacion': valor})
                self.assertEqual(r.context['ventas'].paginator.count, esperado)
                self.assertContains(r, f'<option value="{valor}" selected>')
        self.assertEqual(self.client.get(url, {'clasificacion': 'xyz'}).context['ventas'].paginator.count, 3)

    def test_filtro_se_conserva_al_paginar(self):
        self.producir(AA=600)
        for _ in range(6):
            self.vender(tipo=self.AA.id, cantidad_cubetas='1', precio_unitario='13000')
        r = self.client.get(reverse('registrar_venta'), {'clasificacion': 'AA'})
        self.assertContains(r, '?page=2&amp;clasificacion=AA')

    def test_no_hay_doble_signo_de_pesos(self):
        self.vender()
        r = self.client.get(reverse('registrar_venta'))
        self.assertContains(r, '<td>$12.000</td>')
        self.assertContains(r, '<td>$36.000</td>')
        self.assertNotContains(r, '$$')

    def test_produccion_no_se_borra_si_hay_ventas_que_dependen(self):
        self.vender(cantidad_cubetas='5')
        reg = RegistroProduccion.objects.get()
        r = self.client.post(reverse('eliminar_produccion', args=[reg.id]), follow=True)
        self.assertTrue(RegistroProduccion.objects.filter(pk=reg.pk).exists())
        self.assertContains(r, 'No se puede')


class ConsumoEInventario(BaseGalpon):
    def setUp(self):
        super().setUp()
        Lote.objects.create(nombre='Lote iniciador', etapa='iniciador', cantidad_inicial=100,
                            fecha_ingreso=timezone.localdate())
        Alimento.objects.create(tipo='iniciador', cantidad_bultos=10, kilos_por_bulto=40,
                                costo_unitario=Decimal('90000'), proveedor='Proveedor prueba')

    def consumir(self, **extra):
        datos = {'tipo_alimento': 'iniciador', 'bultos_consumidos': '2', 'gallinas_alimentadas': '80'}
        datos.update(extra)
        return self.client.post(reverse('registrar_consumo'), datos)

    def test_consumo_con_gallinas_alimentadas(self):
        r = self.consumir()
        self.assertEqual(r.status_code, 302, r.content[:600])
        c = RegistroConsumo.objects.get()
        self.assertEqual((c.gallinas_alimentadas, c.poblacion_gallinas), (80, 100))
        self.assertEqual(c.consumo_gramos_por_gallina, 1000.0)  # 2 bultos x 40 kg / 80 gallinas
        self.assertEqual(c.stock_restante, Decimal('8'))
        self.assertEqual(Inventario.objects.get(tipo='alimento').stock_actual, Decimal('8'))

    def test_gallinas_obligatorias_y_no_mayores_a_la_poblacion(self):
        self.assertContains(self.consumir(gallinas_alimentadas=''), 'Indica a cuántas gallinas')
        self.assertContains(self.consumir(gallinas_alimentadas='101'), 'solo hay 100 gallinas vivas')
        self.assertContains(self.consumir(gallinas_alimentadas='0'), 'Indica a cuántas gallinas')
        self.assertFalse(RegistroConsumo.objects.exists())

    def test_mortalidad_reduce_la_poblacion_valida(self):
        lote = Lote.objects.get(nombre='Lote iniciador')
        RegistroMortalidad.objects.create(lote=lote, fecha=timezone.localdate(), cantidad=30)
        self.assertContains(self.consumir(gallinas_alimentadas='80'), 'solo hay 70 gallinas vivas')
        self.assertEqual(self.consumir(gallinas_alimentadas='70').status_code, 302)

    def test_no_consume_mas_bultos_de_los_que_hay(self):
        self.assertContains(self.consumir(bultos_consumidos='11'), 'Solo quedan 10 bultos')

    def test_registros_antiguos_sin_gallinas_usan_la_poblacion(self):
        viejo = RegistroConsumo(tipo_alimento='iniciador', bultos_consumidos=Decimal('2'), poblacion_gallinas=100)
        viejo.save()
        self.assertIsNone(viejo.gallinas_alimentadas)
        self.assertEqual(viejo.consumo_gramos_por_gallina, 800.0)
        self.assertContains(self.client.get(reverse('registrar_consumo')), '<td data-campo="gallinas-alimentadas">—</td>')

    def test_inventario_muestra_gallinas_por_etapa_y_total(self):
        # Las migraciones de Jeffry crean un "Lote principal" de 1000 gallinas sin etapa.
        sin_etapa = sum(l.aves_vivas for l in Lote.objects.filter(etapa__isnull=True))
        self.assertEqual(sin_etapa, 1000)
        Lote.objects.create(nombre='Lote engorde', etapa='engorde', cantidad_inicial=50, fecha_ingreso=timezone.localdate())
        r = self.client.get(reverse('inventario'))
        por_etapa = {p['nombre']: p['cantidad'] for p in r.context['poblacion_por_etapa']}
        self.assertEqual(por_etapa, {'Iniciador': 100, 'Engorde': 50, 'Finalizador': 0, 'Medicado': 0,
                                     'Sin etapa asignada': 1000})
        self.assertEqual(r.context['total_gallinas'], 1150)
        self.assertContains(r, 'Sin etapa asignada')
        # Si todos los lotes tienen etapa, la tarjeta "Sin etapa asignada" no aparece
        Lote.objects.filter(etapa__isnull=True).update(etapa='finalizador')
        r = self.client.get(reverse('inventario'))
        self.assertNotContains(r, 'Sin etapa asignada')
        self.assertEqual(r.context['total_gallinas'], 1150)

    def test_boton_eliminar_alimento_solo_administrador(self):
        url = reverse('registrar_alimento')
        self.assertContains(self.client.get(url), "/alimento/eliminar/")
        normal = User.objects.create_user('normal', 'normal@example.com', 'Clave-prueba-123')
        self.client.force_login(normal)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "/alimento/eliminar/")
        self.assertNotContains(r, '$$')

    def test_alimento_lee_numeros_con_punto_de_miles_y_decimales(self):
        datos = {'tipo': 'engorde', 'cantidad_bultos': '2', 'kilos_por_bulto': '40.5',
                 'costo_unitario': '85.000', 'proveedor': 'Proveedor prueba'}
        self.assertEqual(self.client.post(reverse('registrar_alimento'), datos).status_code, 302)
        a = Alimento.objects.get(tipo='engorde')
        self.assertEqual((a.kilos_por_bulto, a.costo_unitario), (Decimal('40.5'), Decimal('85000')))
        # La pantalla de edición muestra el costo como "85.000"; al guardar sin cambios no debe volverse 85
        r = self.client.get(reverse('editar_alimento', args=[a.pk]))
        self.assertContains(r, 'value="85.000"')
        datos.update(kilos_por_bulto='40.50', costo_unitario='85.000')
        self.assertEqual(self.client.post(reverse('editar_alimento', args=[a.pk]), datos).status_code, 302)
        a.refresh_from_db()
        self.assertEqual((a.kilos_por_bulto, a.costo_unitario), (Decimal('40.5'), Decimal('85000')))
        self.assertEqual(a.costo_total, Decimal('170000'))


class OtrosModulos(BaseGalpon):
    def setUp(self):
        super().setUp()
        self.lote = Lote.objects.create(nombre='Lote A', etapa='iniciador', cantidad_inicial=100,
                                        fecha_ingreso=timezone.localdate())

    def test_vacunacion_registrar_y_listar(self):
        r = self.client.post(reverse('vacunacion_registrar'), {
            'lote': self.lote.id, 'fecha_aplicacion': self.hoy, 'vacuna': 'newcastle',
            'gallinas_vacunadas': '90', 'dias_para_refuerzo': '0'})
        self.assertEqual(r.status_code, 302, r.content[:600])
        self.assertEqual(RegistroVacunacion.objects.get().gallinas_vacunadas, 90)
        self.assertContains(self.client.get(reverse('vacunacion_lista')), 'Newcastle')

    def test_mortalidad_registrar(self):
        r = self.client.post(reverse('mortalidad_registrar'), {
            'lote': self.lote.id, 'fecha': self.hoy, 'cantidad': '3', 'causa': 'enfermedad'})
        self.assertEqual(r.status_code, 302, r.content[:600])
        self.lote.refresh_from_db()
        self.assertEqual(self.lote.aves_vivas, 97)
        # Los totales de las listas coinciden con la suma lote por lote
        esperado = (sum(l.cantidad_inicial for l in Lote.objects.all()), sum(l.aves_vivas for l in Lote.objects.all()))
        for nombre in ('mortalidad_lista', 'vacunacion_lista'):
            r = self.client.get(reverse(nombre))
            self.assertEqual((r.context['total_inicial_global'], r.context['total_actual_global']), esperado)

    def test_gasto_registrar(self):
        r = self.client.post(reverse('registrar_gasto'), {
            'categoria': 'transporte', 'descripcion': 'Flete', 'monto': '50000'})
        self.assertEqual(r.status_code, 302, r.content[:600])
        self.assertEqual(GastoOperativo.objects.get().monto, Decimal('50000'))

    def test_editar_gasto_conserva_el_monto_con_punto_de_miles(self):
        g = GastoOperativo.objects.create(categoria='transporte', descripcion='Flete', monto=Decimal('50000'))
        self.assertContains(self.client.get(reverse('editar_gasto', args=[g.pk])), 'value="50.000"')
        r = self.client.post(reverse('editar_gasto', args=[g.pk]),
                             {'categoria': 'transporte', 'descripcion': 'Flete', 'monto': '50.000'})
        self.assertEqual(r.status_code, 302)
        g.refresh_from_db()
        self.assertEqual(g.monto, Decimal('50000'))
        respuesta = self.client.post(reverse('registrar_gasto'), {
            'categoria': 'transporte', 'descripcion': 'Peaje', 'monto': '1500.5',
        })
        self.assertContains(respuesta, 'pesos colombianos enteros')
        self.assertFalse(GastoOperativo.objects.filter(descripcion='Peaje').exists())

    def test_pantallas_cargan(self):
        for nombre in ['accounts:home', 'registrar_venta', 'registrar_produccion', 'precios_cubeta',
                       'registrar_consumo', 'inventario', 'vacunacion_lista', 'vacunacion_registrar',
                       'mortalidad_lista', 'mortalidad_registrar', 'registrar_alimento', 'registrar_gasto',
                       'registrar_cliente', 'reporte_rentabilidad', 'descargar_reporte_excel']:
            with self.subTest(pagina=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)
