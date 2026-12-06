from decimal import Decimal, InvalidOperation

from django.db.models import BigIntegerField, F, Sum, Value
from django.db.models.functions import Cast, Greatest

from .numeros import convertir_numero
from .models import (
    CAMPOS_CLASIFICACION, HUEVOS_POR_CUBETA, Abono, ClasificacionHuevo, ControlStockHuevos,
    ProduccionTipo, RegistroProduccion, Venta,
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
        return convertir_numero(texto).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        raise ValueError('Lo que pagó debe ser un número válido.')


def pago_de_la_venta(venta):
    """El abono "Pago al momento de la venta" que se creó junto con esta venta (o None).

    No hay una relación directa entre abono y venta, así que se identifica de forma estricta:
    mismo cliente, fecha, nota y usuario, creado en los 10 segundos siguientes a la venta.
    """
    from datetime import timedelta
    if venta.creado_en is None:
        return None
    return (Abono.objects
            .filter(cliente_id=venta.cliente_id, fecha=venta.fecha, registrado_por_id=venta.registrado_por_id,
                    nota=f'Pago al momento de la venta del {venta.fecha:%d/%m/%Y}',
                    creado_en__gte=venta.creado_en, creado_en__lte=venta.creado_en + timedelta(seconds=10))
            .order_by('creado_en').first())


def stock_cubetas_por_tipo(excluir_venta=None):
    """Cubetas disponibles de cada tipo (Johan): lo producido menos lo vendido.

    Devuelve {id_del_tipo: cubetas}. Al editar una venta se pasa su id en
    excluir_venta para que sus propias cubetas cuenten como disponibles.
    """
    producido = dict(
        ProduccionTipo.objects.order_by().values_list('tipo').annotate(t=Sum('cubetas'))
    )
    ventas = Venta.objects.all()
    if excluir_venta is not None:
        ventas = ventas.exclude(pk=excluir_venta)
    vendido = dict(ventas.order_by().values_list('tipo').annotate(t=Sum('cantidad_cubetas')))
    return {t: producido.get(t, 0) - vendido.get(t, 0) for t in set(producido) | set(vendido)}


def clasificacion_de_tipo(tipo):
    """Clasificación (A, AA, AAA, Jumbo) que corresponde a un tipo de cubeta, o '' si no tiene."""
    if tipo is None:
        return ''
    return tipo.nombre if tipo.nombre in ClasificacionHuevo.values else ''


def guardar_venta(form, usuario, pago_texto=''):
    """Valida, revisa el stock por tipo de cubeta y guarda la venta.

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

    # INTEGRACIÓN: el stock se revisa por tipo de cubeta, que es como se registra
    # la producción. Al editar, no cuenta la venta original.
    disponibles = stock_cubetas_por_tipo(excluir_venta=venta.pk).get(venta.tipo_id, 0)
    quedaria = disponibles - venta.cantidad_cubetas
    # Al editar, solo se bloquea si el cambio EMPEORA el stock. Antes, con un tipo ya en negativo
    # (las ventas antiguas "Sin clasificar" quedaron en -4) no se podía ni corregir la fecha de una venta.
    original = (Venta.objects.filter(pk=venta.pk).values('tipo_id', 'cantidad_cubetas').first()
                if venta.pk else None)
    if original and original['tipo_id'] == venta.tipo_id:
        empeora = quedaria < 0 and venta.cantidad_cubetas > original['cantidad_cubetas']
    else:
        empeora = quedaria < 0
    if empeora:
        form.add_error(
            'cantidad_cubetas',
            f'Stock insuficiente de cubetas {venta.tipo.nombre}. '
            f'Solo hay {max(disponibles, 0)} disponibles.'
        )
        return False

    huevos = venta.cantidad_cubetas * HUEVOS_POR_CUBETA
    # La clasificación sale del tipo elegido. Si el tipo es "Sin clasificar" (ventas
    # antiguas) se conserva lo que la venta ya tenía guardado.
    clasificacion = clasificacion_de_tipo(venta.tipo)
    if clasificacion:
        venta.clasificacion = clasificacion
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