"""Comandos de la etapa 5: conciliar_datos (solo lectura) e importar_registros_johan (simula por defecto)."""
import io
import shutil
import sqlite3
import tempfile
from decimal import Decimal
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase
from django.utils import timezone

from .models import Abono, Alimento, Cliente, GastoOperativo, RegistroProduccion, TipoCubeta, Venta
from .stock_huevos import stock_cubetas_por_tipo

P = 'Galpon_Proyecto_'


def ejecutar(*args, **kw):
    salida = io.StringIO()
    call_command(*args, stdout=salida, **kw)
    return salida.getvalue()


class Conciliar(TestCase):
    def test_detecta_problemas_sin_modificar_nada(self):
        hoy = timezone.localdate()
        cliente = Cliente.objects.create(nombre='Ana')
        for _ in range(2):
            Abono.objects.create(cliente=cliente, fecha=hoy, monto=Decimal('1000'))
        Alimento.objects.create(tipo='engorde', cantidad_bultos=1, kilos_por_bulto=400,
                                costo_unitario=Decimal('1000'), proveedor='P')
        GastoOperativo.objects.create(categoria='insumos', descripcion='Purina', monto=Decimal('5000'))
        antes = (Abono.objects.count(), Alimento.objects.count(), GastoOperativo.objects.count())
        texto = ejecutar('conciliar_datos')
        self.assertIn('integrity_check: ok', texto)
        self.assertIn('Abono: 2 registros iguales', texto)
        self.assertIn('pagó más de lo que compró', texto)
        self.assertIn('400.00 kg por bulto', texto)
        self.assertIn('Gasto', texto)
        self.assertIn('"Purina"', texto)
        self.assertEqual(antes, (Abono.objects.count(), Alimento.objects.count(), GastoOperativo.objects.count()))

    def test_base_limpia(self):
        texto = ejecutar('conciliar_datos')
        self.assertIn('ningún duplicado exacto', texto)
        self.assertIn('totales de ventas, alimento y producción coinciden', texto)


class ImportarJohan(TestCase):
    """Base de origen mínima con el mismo formato que la de Johan."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.origen = self.dir / 'johan.sqlite3'
        db = sqlite3.connect(self.origen)
        db.executescript(f'''
            create table auth_user (id integer, username text);
            create table {P}cliente (id integer, nombre text, telefono text, creado_en text);
            create table {P}tipocubeta (id integer, nombre text);
            create table {P}registroproduccion (id integer, fecha text, cantidad_huevos_rotos integer, creado_en text);
            create table {P}producciontipo (id integer, registro_id integer, tipo_id integer, huevos integer);
            create table {P}venta (id integer, fecha text, cliente_id integer, tipo_id integer, cantidad_cubetas integer,
                                   cantidad_huevos integer, precio_unitario text, clasificacion text,
                                   registrado_por_id integer, creado_en text);
            create table {P}abono (id integer, fecha text, cliente_id integer, monto text, nota text,
                                   registrado_por_id integer, creado_en text);
            insert into {P}cliente values (1, 'Cliente Ejemplo', '300', '2026-12-01 10:00:00.000000');
            insert into {P}tipocubeta values (7, 'A');
            insert into {P}registroproduccion values (1, '2026-12-01', 0, '2026-12-01 11:00:00.000000');
            insert into {P}producciontipo values (1, 1, 7, 310);
            insert into {P}venta values (1, '2026-12-01', 1, 7, 5, 150, '12000', 'A', null, '2026-12-01 12:00:00.000000');
            insert into {P}abono values (1, '2026-12-01', 1, '60000', '', null, '2026-12-01 12:00:01.000000');
            insert into {P}abono values (2, '2026-12-01', 1, '1000', 'duplicado', null, '2026-12-01 12:00:02.000000');
        ''')
        db.commit(); db.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_simulacion_no_guarda_nada(self):
        texto = ejecutar('importar_registros_johan', str(self.origen))
        self.assertIn('SIMULACIÓN', texto)
        self.assertIn('ventas: 1', texto)
        self.assertFalse(Cliente.objects.filter(nombre='Cliente Ejemplo').exists())
        self.assertFalse(RegistroProduccion.objects.exists())

    def test_aplicar_exige_respaldo_identico(self):
        with self.assertRaisesMessage(CommandError, 'indica --respaldo'):
            ejecutar('importar_registros_johan', str(self.origen), aplicar=True)

    def test_importa_una_sola_vez_y_omite_abonos_elegidos(self):
        from django.db import connection
        from unittest import mock
        # En pruebas la base es temporal: se simula que el respaldo es idéntico.
        with mock.patch('Galpon_Proyecto.management.commands.importar_registros_johan._huella', return_value='x'), \
                mock.patch.object(Path, 'is_file', return_value=True):
            texto = ejecutar('importar_registros_johan', str(self.origen), aplicar=True, respaldo='r',
                             omitir_abonos='2')
            self.assertIn('Cambios GUARDADOS', texto)
            self.assertIn('OMITIDO por decisión', texto)
            a = TipoCubeta.objects.get(nombre='A')
            self.assertEqual(RegistroProduccion.objects.get().cantidad_cubetas, 10)   # 310 huevos -> 10 cubetas
            self.assertEqual(stock_cubetas_por_tipo()[a.id], 5)
            venta = Venta.objects.get()
            self.assertEqual((venta.cliente.nombre, venta.total), ('Cliente Ejemplo', Decimal('60000')))
            self.assertEqual(list(Abono.objects.values_list('monto', flat=True)), [Decimal('60000')])
            texto = ejecutar('importar_registros_johan', str(self.origen), aplicar=True, respaldo='r',
                             omitir_abonos='2')
            self.assertIn('Nada nuevo que incorporar', texto)
        self.assertEqual((Cliente.objects.count(), Venta.objects.count(), Abono.objects.count()), (1, 1, 1))
