"""Revisión de integridad y calidad de los datos. SOLO LECTURA: no modifica nada.

Uso:  python manage.py conciliar_datos
Devuelve código 0 aunque encuentre avisos: es un informe para que una persona decida.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import connection
from django.db.models import Count, Sum
from django.utils import timezone

from Galpon_Proyecto.models import (HUEVOS_POR_CUBETA, NOMBRE_SIN_CLASIFICAR, Abono, Alimento, Cliente,
                                    GastoOperativo, Inventario, Lote, ProduccionTipo, RegistroConsumo,
                                    RegistroMortalidad, RegistroProduccion, RegistroVacunacion, TipoCubeta,
                                    Venta, stock_alimento)
from Galpon_Proyecto.stock_huevos import stock_cubetas_por_tipo

PALABRAS_ALIMENTO = ('purina', 'comida', 'alimento', 'concentrado', 'bulto', 'maiz', 'maíz', 'iniciador',
                     'engorde', 'finalizador')


class Command(BaseCommand):
    help = 'Revisa integridad, duplicados, negativos, fechas y cálculos (solo lectura).'

    def handle(self, *args, **opts):
        self.avisos = 0
        self.stdout.write(f"Base: {connection.settings_dict['NAME']}\n")
        self.integridad()
        self.duplicados()
        self.negativos()
        self.fechas()
        self.calculos()
        self.posibles_dobles_registros()
        self.stdout.write(f'\nTOTAL DE AVISOS: {self.avisos}')

    def titulo(self, texto):
        self.stdout.write(f'\n== {texto}')

    def aviso(self, texto):
        self.avisos += 1
        self.stdout.write(f'  ! {texto}')

    def ok(self, texto):
        self.stdout.write(f'  ok {texto}')

    # ------------------------------------------------------------------
    def integridad(self):
        self.titulo('Integridad de la base y relaciones entre tablas')
        with connection.cursor() as c:
            c.execute('PRAGMA integrity_check')
            r = c.fetchone()[0]
            (self.ok if r == 'ok' else self.aviso)(f'integrity_check: {r}')
            c.execute('PRAGMA foreign_key_check')
            huerfanos = c.fetchall()
        if huerfanos:
            for h in huerfanos[:20]:
                self.aviso(f'registro sin su relación: tabla {h[0]} fila {h[1]} -> {h[2]}')
        else:
            self.ok('sin registros huérfanos (claves foráneas correctas)')

    def duplicados(self):
        self.titulo('Duplicados exactos (mismos datos, distinto id)')
        grupos = [
            (RegistroProduccion, ['fecha', 'cantidad_huevos', 'cantidad_huevos_rotos']),
            (Venta, ['fecha', 'cliente', 'tipo', 'cantidad_cubetas', 'precio_unitario']),
            (Abono, ['fecha', 'cliente', 'monto']),
            (Alimento, ['fecha', 'tipo', 'cantidad_bultos', 'costo_unitario', 'proveedor']),
            (GastoOperativo, ['fecha', 'categoria', 'descripcion', 'monto']),
            (RegistroConsumo, ['fecha', 'tipo_alimento', 'bultos_consumidos']),
            (RegistroMortalidad, ['fecha', 'lote', 'cantidad']),
            (RegistroVacunacion, ['fecha_aplicacion', 'lote', 'vacuna', 'gallinas_vacunadas']),
            (Cliente, ['nombre']),
        ]
        encontrados = 0
        for modelo, campos in grupos:
            for g in modelo.objects.values(*campos).annotate(n=Count('id')).filter(n__gt=1).order_by():
                encontrados += 1
                ids = list(modelo.objects.filter(**{k: g[k] for k in campos}).values_list('id', flat=True))
                self.aviso(f'{modelo.__name__}: {g["n"]} registros iguales {ids} {({k: g[k] for k in campos})}')
        nombres = defaultdict(list)
        for c in Cliente.objects.all():
            nombres[c.nombre.strip().lower()].append(c.id)
        for n, ids in nombres.items():
            if len(ids) > 1:
                encontrados += 1
                self.aviso(f'Clientes con el mismo nombre (mayúsculas/espacios): "{n}" {ids}')
        if not encontrados:
            self.ok('ningún duplicado exacto')

        self.titulo('Posibles duplicados (mismo día, revisar a mano)')
        posibles = 0
        for f in RegistroProduccion.objects.values('fecha').annotate(n=Count('id')).filter(n__gt=1).order_by('fecha'):
            regs = list(RegistroProduccion.objects.filter(fecha=f['fecha']).values_list('id', 'cantidad_huevos'))
            posibles += 1
            self.aviso(f'Producción: {f["n"]} registros el {f["fecha"]} (id, huevos) {regs}')
        for v in (Venta.objects.values('fecha', 'cliente__nombre').annotate(n=Count('id')).filter(n__gt=1)
                  .order_by('fecha')):
            posibles += 1
            self.aviso(f'Ventas: {v["n"]} al cliente "{v["cliente__nombre"]}" el {v["fecha"]}')
        if not posibles:
            self.ok('ninguno')

    def negativos(self):
        self.titulo('Cantidades negativas o imposibles')
        nombres = dict(TipoCubeta.objects.values_list('id', 'nombre'))
        stock = stock_cubetas_por_tipo()
        for t, n in sorted(stock.items()):
            (self.aviso if n < 0 else self.ok)(f'stock de cubetas {nombres.get(t, t)}: {n}')
        for codigo, nombre in Alimento.TIPOS:
            s = stock_alimento(codigo)
            if s < 0:
                self.aviso(f'stock de alimento {nombre}: {s} bultos')
        for lote in Lote.objects.all():
            if lote.aves_vivas < 0:
                self.aviso(f'Lote "{lote.nombre}": {lote.aves_vivas} aves vivas')
        for i in Inventario.objects.filter(stock_actual__lt=0):
            self.aviso(f'Inventario {i.tipo}: stock {i.stock_actual}')
        for c in Cliente.objects.all():
            if c.total_pagado > c.total_comprado:
                self.aviso(f'Cliente "{c.nombre}" pagó más de lo que compró: '
                           f'{c.total_pagado} > {c.total_comprado} (saldo a favor)')
        for a in Alimento.objects.filter(kilos_por_bulto__gt=100):
            self.aviso(f'Alimento {a.id} ({a.fecha}): {a.kilos_por_bulto} kg por bulto (¿40?)')

    def fechas(self):
        self.titulo('Fechas')
        hoy = timezone.localdate()
        revisar = [(RegistroProduccion, 'fecha'), (Venta, 'fecha'), (Abono, 'fecha'), (Alimento, 'fecha'),
                   (GastoOperativo, 'fecha'), (RegistroConsumo, 'fecha'), (RegistroMortalidad, 'fecha'),
                   (RegistroVacunacion, 'fecha_aplicacion')]
        problemas = 0
        for modelo, campo in revisar:
            tiene_creado = any(f.name == 'creado_en' for f in modelo._meta.fields)
            for obj in modelo.objects.all():
                fecha = getattr(obj, campo)
                if fecha > hoy:
                    problemas += 1
                    self.aviso(f'{modelo.__name__} {obj.pk}: fecha futura {fecha}')
                if tiene_creado and obj.creado_en:
                    creado = timezone.localtime(obj.creado_en).date()
                    if fecha < creado - timedelta(days=60):
                        problemas += 1
                        self.aviso(f'{modelo.__name__} {obj.pk}: fecha {fecha} es {(creado - fecha).days} días '
                                   f'anterior a cuando se registró ({creado})')
        if not problemas:
            self.ok('sin fechas futuras ni muy anteriores a su registro')

    def calculos(self):
        self.titulo('Cálculos guardados')
        errores = 0
        for v in Venta.objects.all():
            if v.total != v.cantidad_cubetas * v.precio_unitario:
                errores += 1
                self.aviso(f'Venta {v.pk}: total {v.total} != {v.cantidad_cubetas} x {v.precio_unitario}')
        for a in Alimento.objects.all():
            if a.costo_total != a.cantidad_bultos * a.costo_unitario:
                errores += 1
                self.aviso(f'Alimento {a.pk}: costo total {a.costo_total} != {a.cantidad_bultos} x {a.costo_unitario}')
        sumas = {s['registro_id']: s for s in ProduccionTipo.objects.values('registro_id')
                 .annotate(h=Sum('huevos'), c=Sum('cubetas')).order_by()}
        for r in RegistroProduccion.objects.all():
            s = sumas.get(r.pk)
            if s and (s['h'], s['c']) != (r.cantidad_huevos, r.cantidad_cubetas):
                errores += 1
                self.aviso(f'Producción {r.pk}: total {r.cantidad_huevos} huevos/{r.cantidad_cubetas} cubetas '
                           f'!= suma por tipo {s["h"]}/{s["c"]}')
        for t in TipoCubeta.objects.exclude(nombre=NOMBRE_SIN_CLASIFICAR):
            det = list(ProduccionTipo.objects.filter(tipo=t).order_by('registro__fecha', 'registro_id'))
            huevos = sum(d.huevos for d in det)
            cubetas = sum(d.cubetas for d in det)
            if cubetas != huevos // HUEVOS_POR_CUBETA or (det and det[-1].sobrantes != huevos % HUEVOS_POR_CUBETA):
                errores += 1
                self.aviso(f'Tipo {t.nombre}: {cubetas} cubetas y sobrantes {det[-1].sobrantes if det else 0} '
                           f'no cuadran con {huevos} huevos')
        if not errores:
            self.ok('totales de ventas, alimento y producción coinciden con sus partes')

    def posibles_dobles_registros(self):
        self.titulo('Gastos que parecen compras de alimento (posible doble registro con Alimento)')
        encontrados = 0
        for g in GastoOperativo.objects.all():
            if any(p in g.descripcion.lower() for p in PALABRAS_ALIMENTO):
                cerca = Alimento.objects.filter(fecha__range=(g.fecha - timedelta(days=3), g.fecha + timedelta(days=3)))
                suma = cerca.aggregate(t=Sum('costo_total'))['t'] or Decimal('0')
                encontrados += 1
                self.aviso(f'Gasto {g.pk} "{g.descripcion}" {g.fecha} ${g.monto:,.0f}: compras de alimento ±3 días '
                           f'= {cerca.count()} (${suma:,.0f})')
        if not encontrados:
            self.ok('ninguno')
