"""Incorpora los registros que solo existen en la base de Johan (cliente, producción, ventas, abonos).

    python manage.py importar_registros_johan RUTA_BASE_JOHAN                      -> SIMULACIÓN (no guarda nada)
    python manage.py importar_registros_johan RUTA_BASE_JOHAN --aplicar --respaldo RUTA_DEL_RESPALDO
    Opcional: --omitir-abonos ID,ID  --omitir-producciones ID,ID   (ids en la base de origen)

- Reconoce cada registro por su fecha y hora de creación (creado_en), nunca por el id: la base asigna ids
  nuevos y no hay choques. Volver a ejecutarlo no duplica nada.
- Clientes por nombre exacto: no se duplican.
- Cubetas y sobrantes los recalcula la aplicación, como al registrar desde la pantalla.
- Todo en una transacción: si algo falla, no queda nada a medias.
- Para aplicar exige un respaldo idéntico (misma huella SHA-256) de la base actual.
"""
import hashlib
from decimal import Decimal
import sqlite3
from datetime import datetime, timezone as dt_tz
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from Galpon_Proyecto.models import (Abono, Cliente, ProduccionTipo, RegistroProduccion, TipoCubeta, Venta,
                                    recalcular_tipos)
from Galpon_Proyecto.stock_huevos import stock_cubetas_por_tipo

P = 'Galpon_Proyecto_'


class Simulacion(Exception):
    pass


def _huella(ruta):
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


def _utc(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=dt_tz.utc)   # SQLite guarda UTC sin zona


def _clave(fecha_hora):
    return fecha_hora.astimezone(dt_tz.utc).strftime('%Y-%m-%d %H:%M:%S.%f')


class Command(BaseCommand):
    help = 'Simula (por defecto) o aplica la incorporación de los registros adicionales de Johan.'

    def add_arguments(self, parser):
        parser.add_argument('origen', help='Ruta de la base de datos de Johan (se abre solo para lectura).')
        parser.add_argument('--aplicar', action='store_true', help='Guardar los cambios (sin esto, solo simula).')
        parser.add_argument('--respaldo', help='Respaldo de la base actual, obligatorio con --aplicar.')
        parser.add_argument('--omitir-abonos', default='',
                            help='Ids (en la base de Johan) de abonos que NO se deben copiar, separados por comas.')
        parser.add_argument('--omitir-producciones', default='',
                            help='Ids (en la base de Johan) de registros de producción que NO se deben copiar '
                                 '(decisión D3: posibles repetidos del 01/12), separados por comas.')

    def handle(self, origen, aplicar=False, respaldo=None, omitir_abonos='', omitir_producciones='', **opts):
        try:
            self.omitir_abonos = {int(x) for x in omitir_abonos.split(',') if x.strip()}
            self.omitir_producciones = {int(x) for x in omitir_producciones.split(',') if x.strip()}
        except ValueError:
            raise CommandError('--omitir-abonos / --omitir-producciones: escribe ids numéricos separados por '
                               'comas, p. ej. 12,13')
        destino = connection.settings_dict['NAME']
        if not Path(origen).is_file():
            raise CommandError(f'No existe la base de origen: {origen}')
        if Path(origen).resolve() == Path(destino).resolve():
            raise CommandError('La base de origen y la de destino son la misma.')
        if aplicar:
            if not respaldo or not Path(respaldo).is_file():
                raise CommandError('Para aplicar, indica --respaldo con una copia de la base actual.')
            if _huella(respaldo) != _huella(destino):
                raise CommandError('El respaldo no es idéntico a la base actual (huella distinta). Haz uno nuevo.')

        self.stdout.write(f"{'APLICANDO' if aplicar else 'SIMULACIÓN (no se guarda nada)'} en {destino}")
        self.origen = sqlite3.connect(f'file:{origen}?mode=ro', uri=True)
        self.origen.row_factory = sqlite3.Row
        nombres = dict(TipoCubeta.objects.values_list('id', 'nombre'))
        antes = {nombres[k]: v for k, v in stock_cubetas_por_tipo().items()}
        try:
            with transaction.atomic():
                resumen = self.incorporar()
                despues = {nombres.get(k, k): v for k, v in stock_cubetas_por_tipo().items()}
                negativos = {k: v for k, v in despues.items() if v < antes.get(k, 0) and v < 0}
                if negativos:
                    raise CommandError(f'La importación dejaría stock negativo: {negativos}. No se guardó nada.')
                if not aplicar:
                    raise Simulacion
        except Simulacion:
            pass

        if not any(v for k, v in resumen.items() if k != 'omitidos'):
            self.stdout.write('Nada nuevo que incorporar (sin duplicados).')
        for grupo, filas in resumen.items():
            self.stdout.write(f'{grupo}: {len(filas)}')
            for f in filas:
                self.stdout.write(f'    {f}')
        self.stdout.write(f'Stock de cubetas antes:   {antes}')
        self.stdout.write(f'Stock de cubetas después: {despues}')
        self.stdout.write('Cambios GUARDADOS.' if aplicar else 'Simulación terminada: la base no cambió.')

    def filas(self, sql, *params):
        return [dict(r) for r in self.origen.execute(sql, params)]

    def incorporar(self):
        resumen = {'clientes': [], 'produccion': [], 'ventas': [], 'abonos': [], 'omitidos': []}
        usuarios = {r['id']: r['username'] for r in self.filas('select id, username from auth_user')}
        clientes = {r['id']: r['nombre'] for r in self.filas(f'select id, nombre from {P}cliente')}
        tipos = {r['id']: r['nombre'] for r in self.filas(f'select id, nombre from {P}tipocubeta')}

        def usuario(i):
            return User.objects.filter(username=usuarios.get(i)).first() if i else None

        def tipo(i):
            return TipoCubeta.objects.get(nombre=tipos[i])

        for c in self.filas(f'select * from {P}cliente'):
            if not Cliente.objects.filter(nombre=c['nombre']).exists():
                nuevo = Cliente.objects.create(nombre=c['nombre'], telefono=c['telefono'])
                Cliente.objects.filter(pk=nuevo.pk).update(creado_en=_utc(c['creado_en']))
                resumen['clientes'].append(f"{c['nombre']}: id {c['id']} -> {nuevo.pk}")

        existentes = {_clave(x) for x in RegistroProduccion.objects.values_list('creado_en', flat=True)}
        tocados = set()
        for r in self.filas(f'select * from {P}registroproduccion'):
            if _clave(_utc(r['creado_en'])) in existentes:
                continue
            if r['id'] in self.omitir_producciones:
                resumen['omitidos'].append(f"producción OMITIDA por decisión: {r['fecha']} (id {r['id']})")
                continue
            nuevo = RegistroProduccion.objects.create(fecha=r['fecha'], cantidad_huevos=0, cantidad_cubetas=0,
                                                      cantidad_huevos_rotos=r['cantidad_huevos_rotos'])
            RegistroProduccion.objects.filter(pk=nuevo.pk).update(creado_en=_utc(r['creado_en']))
            detalle = []
            for d in self.filas(f'select * from {P}producciontipo where registro_id = ?', r['id']):
                t = tipo(d['tipo_id'])
                tocados.add(t)
                ProduccionTipo.objects.create(registro=nuevo, tipo=t, huevos=d['huevos'])
                detalle.append(f"{t.nombre} {d['huevos']}")
            resumen['produccion'].append(f"{r['fecha']} ({', '.join(detalle)} huevos): id {r['id']} -> {nuevo.pk}")
        recalcular_tipos(tocados)

        existentes = {_clave(x) for x in Venta.objects.values_list('creado_en', flat=True)}
        for v in self.filas(f'select * from {P}venta'):
            if _clave(_utc(v['creado_en'])) in existentes:
                continue
            nueva = Venta(fecha=v['fecha'], cliente=Cliente.objects.get(nombre=clientes[v['cliente_id']]),
                          tipo=tipo(v['tipo_id']), cantidad_cubetas=v['cantidad_cubetas'],
                          cantidad_huevos=v['cantidad_huevos'], precio_unitario=Decimal(str(v['precio_unitario'])),
                          clasificacion=v.get('clasificacion') or '', registrado_por=usuario(v['registrado_por_id']))
            nueva.save()
            Venta.objects.filter(pk=nueva.pk).update(creado_en=_utc(v['creado_en']))
            resumen['ventas'].append(f"{v['fecha']} {nueva.cliente} {nueva.tipo} x{nueva.cantidad_cubetas}: "
                                     f"id {v['id']} -> {nueva.pk}")

        existentes = {_clave(x) for x in Abono.objects.values_list('creado_en', flat=True)}
        for a in self.filas(f'select * from {P}abono'):
            if _clave(_utc(a['creado_en'])) in existentes:
                continue
            if a['id'] in self.omitir_abonos:
                resumen['omitidos'].append(f"abono OMITIDO por decisión: {a['fecha']} {clientes[a['cliente_id']]} "
                                         f"${a['monto']} (id {a['id']})")
                continue
            nuevo = Abono.objects.create(fecha=a['fecha'], monto=Decimal(str(a['monto'])), nota=a['nota'] or '',
                                         cliente=Cliente.objects.get(nombre=clientes[a['cliente_id']]),
                                         registrado_por=usuario(a['registrado_por_id']))
            Abono.objects.filter(pk=nuevo.pk).update(creado_en=_utc(a['creado_en']))
            resumen['abonos'].append(f"{a['fecha']} {nuevo.cliente} ${a['monto']}: id {a['id']} -> {nuevo.pk}")
        return resumen
