"""Una sola regla para leer números (numeros.py) en todos los módulos."""
from decimal import Decimal

from django.test import SimpleTestCase
from django.urls import reverse

from .forms import PrecioCubetaField
from .models import Abono, Alimento, Cliente, GastoOperativo, RegistroProduccion, TipoCubeta
from .numeros import convertir_entero, convertir_numero
from .test_integracion import BaseGalpon


class ReglaComun(SimpleTestCase):
    VALIDOS = {
        '85000': '85000', '85.000': '85000', '1.000.000': '1000000', '85.000,50': '85000.50',
        '40,5': '40.5', '40.5': '40.5', '40.50': '40.50', ' 12 000 ': '12000', '0,25': '0.25', '-5': '-5',
    }
    INVALIDOS = ['', 'abc', 'nan', 'NaN', 'inf', 'Infinity', '1e5', '1.2.3', '12,000.50', '$5', '5-', '.5']

    def test_validos(self):
        for texto, esperado in self.VALIDOS.items():
            with self.subTest(texto=texto):
                self.assertEqual(convertir_numero(texto), Decimal(esperado))

    def test_invalidos(self):
        for texto in self.INVALIDOS:
            with self.subTest(texto=texto), self.assertRaises(ValueError):
                convertir_numero(texto)

    def test_igual_que_el_precio_de_las_ventas(self):
        campo = PrecioCubetaField()
        for texto in ('12000', '12.000', '12.000,50', '12,5', '1.000.000'):
            with self.subTest(texto=texto):
                self.assertEqual(convertir_numero(texto), campo.to_python(texto))

    def test_enteros(self):
        self.assertEqual(convertir_entero('1.500'), 1500)
        self.assertEqual(convertir_entero('300'), 300)
        for texto in ('1.5', '15.00', '-3', '2,5', 'nan', '1e3'):
            with self.subTest(texto=texto), self.assertRaises(ValueError):
                convertir_entero(texto)


class EnLosModulos(BaseGalpon):
    def setUp(self):
        super().setUp()
        self.cliente = Cliente.objects.create(nombre='Cliente prueba')

    def test_alimento_rechaza_valores_raros_y_fuera_de_rango(self):
        base = {'tipo': 'engorde', 'cantidad_bultos': '2', 'kilos_por_bulto': '40',
                'costo_unitario': '85000', 'proveedor': 'Proveedor prueba'}
        casos = [({'kilos_por_bulto': 'nan'}, 'Los kilos deben ser un número válido.'),
                 ({'kilos_por_bulto': '1e2'}, 'Los kilos deben ser un número válido.'),
                 ({'kilos_por_bulto': '1000'}, 'no pueden pasar de 999,99'),
                 ({'costo_unitario': 'inf'}, 'El costo debe ser un número válido.'),
                 ({'costo_unitario': '100.000.000'}, 'El costo unitario es demasiado alto.')]
        for cambio, mensaje in casos:
            with self.subTest(cambio=cambio):
                self.assertContains(self.client.post(reverse('registrar_alimento'), {**base, **cambio}), mensaje)
        self.assertFalse(Alimento.objects.exists())

    def test_gasto_rechaza_nan(self):
        r = self.client.post(reverse('registrar_gasto'), {'categoria': 'otro', 'descripcion': 'x', 'monto': 'NaN'})
        self.assertContains(r, 'El monto debe ser un número válido.')
        self.assertFalse(GastoOperativo.objects.exists())

    def test_produccion_no_convierte_decimales_en_enteros(self):
        a = TipoCubeta.objects.get(nombre='A')
        r = self.client.post(reverse('registrar_produccion'),
                             {'fecha': self.hoy, 'cantidad_huevos_rotos': '0', f'huevos_{a.id}': '1.5'})
        self.assertContains(r, 'escribe solo números enteros')
        self.assertFalse(RegistroProduccion.objects.exists())
        self.producir(A='1.500')          # punto de miles sí: 1500 huevos
        self.assertEqual(RegistroProduccion.objects.get().cantidad_huevos, 1500)

    def test_pago_de_venta_y_abono_rechazan_nan(self):
        self.producir(A=300)
        a = TipoCubeta.objects.get(nombre='A')
        r = self.client.post(reverse('registrar_venta'), {
            'fecha': self.hoy, 'cliente': self.cliente.id, 'tipo': a.id, 'cantidad_cubetas': '1',
            'precio_unitario': '12000', 'pago_ahora': 'NaN'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Lo que pagó debe ser un número válido.')
        r = self.client.post(reverse('detalle_cliente', args=[self.cliente.id]),
                             {'monto': 'NaN', 'fecha': self.hoy, 'nota': ''})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Abono.objects.exists())

    def test_precio_de_lista_acepta_el_mismo_formato(self):
        datos = {f'precio_{t.id}': '12.000' for t in TipoCubeta.objects.filter(activo=True)}
        datos[f'precio_{TipoCubeta.objects.get(nombre="AA").id}'] = '13.500,50'
        self.client.post(reverse('precios_cubeta'), datos)
        self.assertEqual(TipoCubeta.objects.get(nombre='A').precio, Decimal('12000'))
        self.assertEqual(TipoCubeta.objects.get(nombre='AA').precio, Decimal('13500.50'))
