from decimal import Decimal, InvalidOperation

from django.db.models import BigIntegerField, F, Sum, Value
from django.db.models.functions import Cast, Greatest

from .models import (
    CAMPOS_CLASIFICACION, HUEVOS_POR_CUBETA, Abono, ControlStockHuevos,
    RegistroProduccion, Venta,
)


def bloquear_stock_huevos():
    ControlStockHuevos.objects.select_for_update().get(pk=1)


def huevos_por_clasificacion(produccion):
    if produccion is None:
        return dict.fromkeys((*CAMPOS_CLASIFICACION, ''), 0)
    huevos = {
        clasificacion: getattr(produccion, campo)
        for clasificacion, campo in CAMPOS_CLASIFICACION.items()
    }
    # Las cubetas registradas conservan el saldo histórico sin tamaño asignado.
    huevos[''] = max(produccion.cantidad_cubetas * HUEVOS_POR_CUBETA - sum(huevos.values()), 0)
    return huevos


def stock_huevos(excluir_venta=None):
    clasificados = sum(Cast(F(campo), BigIntegerField()) for campo in CAMPOS_CLASIFICACION.values())
    capacidad = Cast(F('cantidad_cubetas'), BigIntegerField()) * HUEVOS_POR_CUBETA
    produccion = RegistroProduccion.objects.aggregate(
        **{f'total_{campo}': Sum(campo) for campo in CAMPOS_CLASIFICACION.values()},
        sin_clasificar=Sum(Greatest(capacidad - clasificados, Value(0))),
    )
    disponibles = {
        clasificacion: produccion[f'total_{campo}'] or 0
        for clasificacion, campo in CAMPOS_CLASIFICACION.items()
    }
    disponibles[''] = produccion['sin_clasificar'] or 0

    ventas = Venta.objects.all()
    if excluir_venta is not None:
        ventas = ventas.exclude(pk=excluir_venta)
    for venta in ventas.order_by().values('clasificacion').annotate(cubetas=Sum('cantidad_cubetas')):
        disponibles[venta['clasificacion']] -= venta['cubetas'] * HUEVOS_POR_CUBETA
    return disponibles


def clasificacion_sin_stock(anterior, nueva):
    stock = stock_huevos()
    huevos_anteriores = huevos_por_clasificacion(anterior)
    huevos_nuevos = huevos_por_clasificacion(nueva)
    for clasificacion, disponibles in stock.items():
        saldo = disponibles - huevos_anteriores[clasificacion] + huevos_nuevos[clasificacion]
        if saldo < min(0, disponibles):
            return clasificacion
    return None

def leer_pago(texto):
    """Convierte el texto de 'Pagó ahora' a Decimal. Vacío = 0."""
    texto = (texto or '').strip()
    if not texto:
        return Decimal('0')
    try:
        return Decimal(texto.replace('.', '').replace(',', '.')).quantize(Decimal('0.01'))
    except InvalidOperation:
        raise ValueError('Lo que pagó debe ser un número válido.')


def guardar_venta(form, usuario, pago_texto=''):
    """Valida, revisa el stock por clasificación y guarda la venta.

    Debe llamarse dentro de transaction.atomic() y después de
    bloquear_stock_huevos(). Devuelve True si guardó, False si hubo errores
    (quedan en el formulario).
    """
    if not form.is_valid():
        return False

    venta = form.instance

    # Pago inmediato
    try:
        pago = leer_pago(pago_texto)
    except ValueError as e:
        form.add_error(None, str(e))
        return False

    total = venta.cantidad_cubetas * venta.precio_unitario
    if pago < 0:
        form.add_error(None, 'Lo que pagó no puede ser negativo.')
        return False
    if pago > total:
        form.add_error(None, 'Lo que pagó no puede ser mayor al total de la venta.')
        return False

    # Stock de huevos de esa clasificación (al editar, no cuenta la venta original)
    huevos = venta.cantidad_cubetas * HUEVOS_POR_CUBETA
    disponibles = stock_huevos(excluir_venta=venta.pk).get(venta.clasificacion, 0)
    if huevos > disponibles:
        etiquetas = dict(Venta._meta.get_field('clasificacion').choices)
        nombre = etiquetas.get(venta.clasificacion, 'Sin clasificar')
        cubetas = max(disponibles, 0) // HUEVOS_POR_CUBETA
        form.add_error(
            'cantidad_cubetas',
            f'Stock insuficiente de "{nombre}". Solo hay {cubetas} cubetas disponibles.'
        )
        return False

    es_nueva = venta.pk is None
    venta.cantidad_huevos = huevos
    if es_nueva:
        venta.registrado_por = usuario
    venta.save()

    if es_nueva and pago > 0:
        Abono.objects.create(
            cliente=venta.cliente,
            fecha=venta.fecha,
            monto=pago,
            nota=f'Pago al momento de la venta del {venta.fecha:%d/%m/%Y}',
            registrado_por=usuario,
        )
    return True