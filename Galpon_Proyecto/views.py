from .forms import CantidadInicialLoteForm
from copy import copy
from django.forms import Select
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test 
from django.db.models import Sum, Avg, BigIntegerField, Q
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from django.utils.http import urlencode
from .models import Cliente, Abono, TipoCubeta
from .models import ProduccionTipo, NOMBRE_SIN_CLASIFICAR, recalcular_tipos, actualizar_totales, sobrantes_antes
from django.utils import timezone
from datetime import date
from datetime import datetime
from .models import (RegistroProduccion, RegistroConsumo, RegistroMortalidad,Venta, Alimento, Inventario, AlertaStock, GastoOperativo, stock_alimento, Lote, poblacion_etapa)
from .forms import (RegistroConsumoForm, RegistroMortalidadForm,VentaForm, AlimentoForm, InventarioForm,AgregarBultosForm, GastoOperativoForm)
from django.db import transaction#creado por johan para descargar reporte excel:
from datetime import date
from django.db.models import Sum
from django.db.models.functions import ExtractMonth, Cast, Round
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST
from .reportes import construir_reporte
# creado por johan para CLIENTESS
from .models import Cliente

from .models import RegistroVacunacion 
from .forms import RegistroVacunacionForm 

from datetime import datetime
from django.db.models import Sum
from .forms import RegistroProduccionForm
from .models import HUEVOS_POR_CUBETA, ClasificacionHuevo
from .permisos import solo_administrador
from .numeros import convertir_entero, convertir_numero
from .stock_huevos import pago_de_la_venta, bloquear_stock_huevos, clasificacion_sin_stock, stock_huevos,guardar_venta, leer_pago, stock_cubetas_por_tipo
from django.core.paginator import Paginator

# PRODUCCIÓN (JOHAN)

# PRODUCCIÓN (JOHAN)
class StockInsuficiente(Exception):
    """Se usa para cancelar un cambio que dejaría el stock en negativo."""
    pass


def stock_total_cubetas():
    producidas = RegistroProduccion.objects.aggregate(t=Sum('cantidad_cubetas'))['t'] or 0
    vendidas = Venta.objects.aggregate(t=Sum('cantidad_cubetas'))['t'] or 0
    return producidas - vendidas


def leer_numero(texto, nombre, errores, maximo=1000000):
    """Convierte lo escrito en un entero >= 0. Si está vacío cuenta como 0."""
    if not (texto or '').strip():
        return 0
    try:
        numero = convertir_entero(texto)   # "1500" o "1.500"; "1.5" ya no se vuelve 15
    except ValueError:
        errores.append(f"{nombre}: escribe solo números enteros, sin negativos ni decimales.")
        return 0
    if numero > maximo:
        errores.append(f"{nombre}: la cantidad es demasiado grande.")
        return 0
    return numero


def leer_formulario_produccion(request, tipos):
    """Lee y valida el formulario. Devuelve fecha, huevos por tipo, rotos y la lista de errores."""
    errores = []
    try:
        fecha = datetime.strptime(request.POST.get('fecha', ''), '%Y-%m-%d').date()
        if fecha > timezone.localdate():
            errores.append("La fecha no puede ser futura.")
    except ValueError:
        fecha = None
        errores.append("La fecha no es válida.")

    huevos = {}
    for t in tipos:
        huevos[t.id] = leer_numero(request.POST.get(f'huevos_{t.id}'), f"Cubeta {t.nombre}", errores)
    rotos = leer_numero(request.POST.get('cantidad_huevos_rotos'), "Huevos rotos", errores)

    if not errores and sum(huevos.values()) + rotos == 0:
        errores.append("Escribe los huevos de al menos un tipo (o los huevos rotos).")
    return fecha, huevos, rotos, errores


def mensaje_sin_stock(despues):
    return (f"No se puede: ya se vendieron cubetas que dependen de este registro y quedarían "
            f"{-despues} vendidas de más. Primero ajusta o elimina esas ventas.")


def guardar_produccion(registro, fecha, rotos, huevos_por_tipo, tipos):
    """Guarda el registro y sus tipos, y recalcula cubetas y sobrantes. O se guarda todo o nada."""
    stock_antes = stock_por_tipo()
    with transaction.atomic():
        registro.fecha = fecha
        registro.cantidad_huevos_rotos = rotos
        registro.save()
        existentes = {d.tipo_id: d for d in registro.detalles.all()}
        for t in tipos:
            cantidad = huevos_por_tipo[t.id]
            fila = existentes.get(t.id)
            if cantidad > 0:
                if fila:
                    fila.huevos = cantidad
                    fila.save(update_fields=['huevos'])
                else:
                    ProduccionTipo.objects.create(registro=registro, tipo=t, huevos=cantidad)
            elif fila:
                fila.delete()
        recalcular_tipos(tipos)
        actualizar_totales({registro.pk})
        verificar_stock_no_negativo(stock_antes)

def resumen_registro(registro):
    partes = []
    for d in registro.detalles.select_related('tipo'):
        texto = f"{d.tipo.nombre}: {d.cubetas} {'cubeta' if d.cubetas == 1 else 'cubetas'}"
        if d.sobrantes:
            texto += f" (sobran {d.sobrantes} huevos)"
        partes.append(texto)
    return "Registro guardado. " + (" · ".join(partes) if partes else "Solo huevos rotos.")


def campos_formulario(tipos, valores, fecha, registro_id=None):
    """Una entrada por tipo: lo escrito y los huevos que venían sobrando de antes."""
    return [{
        'tipo': t,
        'valor': valores.get(t.id, ''),
        'previos': sobrantes_antes(t, fecha, registro_id),
    } for t in tipos]


def leer_fechas_filtro(request):
    """Lee ?desde= y ?hasta= de la dirección. Devuelve (desde, hasta, mensaje_de_error)."""
    fechas = {}
    for nombre in ('desde', 'hasta'):
        texto = request.GET.get(nombre, '').strip()
        if not texto:
            continue
        try:
            fechas[nombre] = datetime.strptime(texto, '%Y-%m-%d').date()
        except ValueError:
            return None, None, f"La fecha '{nombre.capitalize()}' no es válida."
    desde, hasta = fechas.get('desde'), fechas.get('hasta')
    if desde and hasta and desde > hasta:
        return None, None, "La fecha 'Desde' no puede ser mayor que la fecha 'Hasta'."
    return desde, hasta, None


def titulo_periodo(desde, hasta):
    if desde and hasta:
        return f"Del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}"
    if desde:
        return f"Desde el {desde:%d/%m/%Y}"
    if hasta:
        return f"Hasta el {hasta:%d/%m/%Y}"
    return "Total general"


def resumen_produccion(columnas, desde, hasta):
    """Suma de huevos y cubetas de cada tipo (y los rotos) entre dos fechas. Sin fechas = todo."""
    detalles = ProduccionTipo.objects.all()
    registros = RegistroProduccion.objects.all()
    if desde:
        detalles = detalles.filter(registro__fecha__gte=desde)
        registros = registros.filter(fecha__gte=desde)
    if hasta:
        detalles = detalles.filter(registro__fecha__lte=hasta)
        registros = registros.filter(fecha__lte=hasta)

    sumas = {s['tipo']: s for s in
             detalles.order_by().values('tipo').annotate(h=Sum('huevos'), c=Sum('cubetas'))}
    filas = [{
        'tipo': t,
        'huevos': sumas[t.id]['h'] if t.id in sumas else 0,
        'cubetas': sumas[t.id]['c'] if t.id in sumas else 0,
    } for t in columnas]
    return {
        'titulo': titulo_periodo(desde, hasta),
        'filas': filas,
        'total_huevos': sum(f['huevos'] for f in filas),
        'total_cubetas': sum(f['cubetas'] for f in filas),
        'rotos': registros.aggregate(r=Sum('cantidad_huevos_rotos'))['r'] or 0,
        'registros': registros.count(),
    }


@login_required
def registrar_produccion(request):
    hoy = timezone.localdate()
    tipos = list(TipoCubeta.objects.filter(activo=True))
    valores, rotos_valor, fecha_valor = {}, '', hoy.isoformat()

    if request.method == 'POST':
        fecha, huevos, rotos, errores = leer_formulario_produccion(request, tipos)
        if not errores:
            try:
                registro = RegistroProduccion(cantidad_huevos=0, cantidad_cubetas=0)
                guardar_produccion(registro, fecha, rotos, huevos, tipos)
                messages.success(request, resumen_registro(registro))
                return redirect('registrar_produccion')
            except StockInsuficiente as e:
                errores.append(str(e))
        for e in errores:
            messages.error(request, e)
        # Se devuelve lo que la persona escribió para que no lo pierda
        valores = {t.id: request.POST.get(f'huevos_{t.id}', '') for t in tipos}
        rotos_valor = request.POST.get('cantidad_huevos_rotos', '')
        fecha_valor = request.POST.get('fecha', '') or fecha_valor

    # Tabla de registros: una columna por tipo (y "Sin clasificar" solo si hay registros viejos)
    columnas = list(TipoCubeta.objects.filter(Q(activo=True) | Q(producciones__isnull=False)).distinct())

    # Filtro por fechas y "Generar suma" (vienen en la dirección: ?desde=...&hasta=...&suma=1)
    desde, hasta, error_fechas = leer_fechas_filtro(request)
    quiere_suma = 'suma' in request.GET
    resumen = resumen_produccion(columnas, desde, hasta) if quiere_suma and not error_fechas else None
    parametros = {}
    if desde:
        parametros['desde'] = desde.isoformat()
    if hasta:
        parametros['hasta'] = hasta.isoformat()
    if quiere_suma:
        parametros['suma'] = 1
    filtros = '&' + urlencode(parametros) if parametros else ''   # para que la paginación conserve el filtro

    registros_qs = RegistroProduccion.objects.order_by('-fecha', '-id').prefetch_related('detalles')
    if desde:
        registros_qs = registros_qs.filter(fecha__gte=desde)
    if hasta:
        registros_qs = registros_qs.filter(fecha__lte=hasta)
    paginator = Paginator(registros_qs, 5)
    registros = paginator.get_page(request.GET.get('page'))
    rango_paginas = paginator.get_elided_page_range(registros.number, on_each_side=1, on_ends=1)
    for r in registros:
        por_tipo = {d.tipo_id: d for d in r.detalles.all()}
        r.celdas = [por_tipo.get(c.id) for c in columnas]

    campos = campos_formulario(tipos, valores, hoy)
    return render(request, 'produccion.html', {
        'registros': registros,
        'rango_paginas': rango_paginas,
        'columnas': columnas,
        'campos': campos,
        'sobrantes_actuales': [c for c in campos if c['previos']],
        'rotos_valor': rotos_valor,
        'fecha_valor': fecha_valor,
        'hoy': hoy,
        'resumen': resumen,
        'error_fechas': error_fechas,
        'desde_valor': desde.isoformat() if desde else request.GET.get('desde', ''),
        'hasta_valor': hasta.isoformat() if hasta else request.GET.get('hasta', ''),
        'hay_filtro': bool(desde or hasta),
        'filtros': filtros,
    })
@login_required
def editar_produccion(request, pk):
    registro = get_object_or_404(RegistroProduccion, pk=pk)
    if registro.detalles.filter(tipo__nombre=NOMBRE_SIN_CLASIFICAR).exists():
        messages.error(request, "Este registro es anterior a los tipos de cubeta (sin clasificar). "
                                "Elimínalo y créalo de nuevo con sus tipos.")
        return redirect('registrar_produccion')

    tipos = list(TipoCubeta.objects.filter(Q(activo=True) | Q(producciones__registro=registro)).distinct())
    valores = {d.tipo_id: str(d.huevos) for d in registro.detalles.all()}
    rotos_valor = str(registro.cantidad_huevos_rotos)
    fecha_valor = registro.fecha.isoformat()

    if request.method == 'POST':
        fecha, huevos, rotos, errores = leer_formulario_produccion(request, tipos)
        if not errores:
            try:
                guardar_produccion(registro, fecha, rotos, huevos, tipos)
                messages.success(request, "Registro actualizado. " + resumen_registro(registro).replace("Registro guardado. ", ""))
                return redirect('registrar_produccion')
            except StockInsuficiente as e:
                errores.append(str(e))
                registro.refresh_from_db()
        for e in errores:
            messages.error(request, e)
        valores = {t.id: request.POST.get(f'huevos_{t.id}', '') for t in tipos}
        rotos_valor = request.POST.get('cantidad_huevos_rotos', '')
        fecha_valor = request.POST.get('fecha', '') or fecha_valor

    return render(request, 'produccion_editar.html', {
        'registro': registro,
        'campos': campos_formulario(tipos, valores, registro.fecha, registro.id),
        'rotos_valor': rotos_valor,
        'fecha_valor': fecha_valor,
        'hoy': timezone.localdate(),
    })


@solo_administrador('registrar_produccion')
def eliminar_produccion(request, pk):
    registro = get_object_or_404(RegistroProduccion, pk=pk)

    if request.method == 'POST':
        tipos = [d.tipo for d in registro.detalles.select_related('tipo')]
        stock_antes = stock_por_tipo()
        try:
            with transaction.atomic():
                registro.delete()
                recalcular_tipos(tipos)   # los sobrantes de los registros siguientes se acomodan solos
                verificar_stock_no_negativo(stock_antes)
            messages.success(request, "Registro eliminado exitosamente")
        except StockInsuficiente as e:
            messages.error(request, str(e))
        return redirect('registrar_produccion')

    return render(request, 'produccion_eliminar.html', {'registro': registro})

# PRECIOS DE LAS CUBETAS (JOHAN)
@login_required
def precios_cubeta(request):
    tipos = list(TipoCubeta.objects.filter(activo=True))
    escrito = {}   # lo que la persona escribió, para no perderlo si hay un error

    if request.method == 'POST':
        nuevos = {}
        hay_error = False
        for t in tipos:
            texto = request.POST.get(f'precio_{t.id}', '').strip()
            escrito[t.id] = texto
            try:
                try:
                    precio = convertir_numero(texto)
                    if precio != precio.to_integral_value():
                        messages.error(request, f'Ingresa el precio de {t.nombre} en pesos colombianos enteros.')
                        hay_error = True
                        continue
                except ValueError:
                    raise InvalidOperation
                if not precio.is_finite() or precio <= 0:
                    raise InvalidOperation
                if precio > Decimal('9999999'):
                    messages.error(request, f"El precio de {t.nombre} es demasiado alto.")
                    hay_error = True
                    continue
                nuevos[t.id] = precio
            except InvalidOperation:
                messages.error(request, f"El precio de {t.nombre} debe ser un número mayor a cero.")
                hay_error = True

        if not hay_error:
            cambios = []
            for t in tipos:
                if t.precio != nuevos[t.id]:
                    cambios.append(f"{t.nombre}: {formato_cop(t.precio)} → {formato_cop(nuevos[t.id])}")
                    t.precio = nuevos[t.id]
                    t.save(update_fields=['precio'])
            if cambios:
                messages.success(request, "Precios actualizados. " + " · ".join(cambios))
            else:
                messages.success(request, "No hubo cambios en los precios.")
            return redirect('precios_cubeta')

    filas = [(t, escrito.get(t.id, str(int(t.precio)))) for t in tipos]
    return render(request, 'precios.html', {'filas': filas})

# CONSUMO DIARIO (JHON)

@login_required
def registrar_consumo(request):
    if request.method == 'POST':
        form = RegistroConsumoForm(request.POST)
        if form.is_valid():
            registro = form.save()

            messages.success(
                request,
                f"Registro guardado. Consumo: "
                f"{registro.consumo_gramos_por_gallina} g/gallina/día. "
                f"Stock restante de {registro.get_tipo_alimento_display()}: "
                f"{registro.stock_restante} bultos."
            )
            if registro.es_consumo_anomalo:
                # Aviso, no bloqueo: el registro ya se guardó; puede ser real (otra etapa) o un error de digitación
                messages.warning(
                    request,
                    f"⚠️ Revisa este registro: {registro.consumo_gramos_por_gallina} g por gallina al día está fuera "
                    f"del rango habitual de una gallina ponedora "
                    f"({int(registro.CONSUMO_MIN_G_AVE)} a {int(registro.CONSUMO_MAX_G_AVE)} g). "
                    f"Si hay un error en los bultos o en las gallinas, corrígelo."
                )
            return redirect('registrar_consumo')
    else:
        form = RegistroConsumoForm()

    # Paginado (20 por página): con años de registros la página llegaba a 2 MB y tardaba 2 s
    paginator = Paginator(RegistroConsumo.objects.all().order_by('-fecha', '-id'), 20)
    registros = paginator.get_page(request.GET.get('page'))
    inventario = Inventario.objects.filter(tipo='alimento').first()
    stock_por_tipo = [
        {'tipo': nombre, 'bultos': stock_alimento(codigo)}
        for codigo, nombre in Alimento.TIPOS
    ]

    poblaciones = {codigo: poblacion_etapa(codigo) for codigo, _ in Alimento.TIPOS}

    return render(request, 'consumo_form.html', {
        'form': form,
        'registros': registros,
        'rango_paginas': paginator.get_elided_page_range(registros.number, on_each_side=1, on_ends=1),
        'inventario': inventario,
        'stock_por_tipo': stock_por_tipo,
        'poblaciones': poblaciones,
        'hay_anomalos': any(r.es_consumo_anomalo for r in registros),
    })


# MORTALIDAD (JEFFRY)
@login_required
@require_POST
@transaction.atomic
def editar_cantidad_inicial(request, pk):
    lote = get_object_or_404(Lote.objects.select_for_update(), pk=pk)
    form = CantidadInicialLoteForm(request.POST, instance=lote, prefix=f'lote-{pk}')
    if form.is_valid():
        lote.save(update_fields=['cantidad_inicial'])
        messages.success(request, f'Cantidad inicial actualizada para {lote.nombre}.')
        return redirect('mortalidad_lista')
    return mostrar_mortalidad(request, form)

def mostrar_mortalidad(request, form_lote=None):
    todos = RegistroMortalidad.objects.select_related('lote', 'registrado_por').order_by('-fecha', '-id')
    total_cantidad = todos.aggregate(Sum('cantidad'))['cantidad__sum'] or 0
    lotes_afectados = todos.values('lote').distinct().count()
    total_registros = todos.count()
    # Paginado (20 por página): con miles de registros la página pesaba 4,7 MB y tardaba 3,5 s
    paginator = Paginator(todos, 20)
    registros = paginator.get_page(request.GET.get('page'))

    # NUEVO: Calcular los totales del inventario de TODOS los lotes
    from .models import Lote
    # Dos consultas en lugar de una por lote: vivas = iniciales - todas las muertes
    total_inicial_global = Lote.objects.aggregate(t=Sum('cantidad_inicial'))['t'] or 0
    total_actual_global = total_inicial_global - (RegistroMortalidad.objects.aggregate(t=Sum('cantidad'))['t'] or 0)

    formularios_lotes = [
        form_lote if form_lote is not None and form_lote.instance.pk == lote.pk
        else CantidadInicialLoteForm(instance=lote, prefix=f'lote-{lote.pk}')
        for lote in Lote.objects.order_by('nombre', 'pk')
    ]
    return render(request, 'mortalidad.html', {
        'formularios_lotes': formularios_lotes,
        'registros': registros,
        'rango_paginas': paginator.get_elided_page_range(registros.number, on_each_side=1, on_ends=1),
        'total_cantidad': total_cantidad,
        'lotes_afectados': lotes_afectados,
        'total_registros': total_registros,
        'total_inicial_global': total_inicial_global,  # <-- Nuevo
        'total_actual_global': total_actual_global,    # <-- Nuevo
    })

@login_required
def mortalidad_lista(request):
    return mostrar_mortalidad(request)


@login_required
def mortalidad_registrar(request):
    if request.method == 'POST':
        form = RegistroMortalidadForm(request.POST)
        if form.is_valid():
            registro = form.save(commit=False)
            registro.registrado_por = request.user
            registro.save()
            messages.success(request, 'Registro de mortalidad guardado correctamente.')
            return redirect('mortalidad_lista')
    else:
        form = RegistroMortalidadForm(initial={'fecha': timezone.localdate()})

    return render(request, 'registrar.html', {'form': form})


@solo_administrador('mortalidad_lista')
def mortalidad_eliminar(request, pk):
    registro = get_object_or_404(RegistroMortalidad, pk=pk)
    
    if request.method == 'POST':
        registro.delete()
        messages.success(request, 'Registro de mortalidad eliminado.')
        return redirect('mortalidad_lista')

    # Si es GET, mostramos la pantalla de confirmación
    return render(request, 'mortalidad_eliminar.html', {'registro': registro})


@login_required
def mortalidad_editar(request, pk):
    registro = get_object_or_404(RegistroMortalidad, pk=pk)
    
    if request.method == 'POST':
        form = RegistroMortalidadForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            messages.success(request, 'Registro de mortalidad actualizado correctamente.')
            return redirect('mortalidad_lista')
    else:
        form = RegistroMortalidadForm(instance=registro)

    return render(request, 'mortalidad_editar.html', {'form': form, 'registro': registro})

# VENTAS (ANDRÉS)
# STOCK POR TIPO DE CUBETA (JOHAN)
def stock_por_tipo():
    """Cubetas disponibles de cada tipo: lo producido menos lo vendido. Devuelve {id_del_tipo: cantidad}."""
    # INTEGRACIÓN: el cálculo vive en stock_huevos.py para que ventas y producción usen el mismo
    return stock_cubetas_por_tipo()


def verificar_stock_no_negativo(antes):
    """Si un cambio dejó algún tipo con más vendido que producido, lo cancela."""
    nombres = dict(TipoCubeta.objects.values_list('id', 'nombre'))
    for tipo_id, ahora in stock_por_tipo().items():
        if ahora < 0 and ahora < antes.get(tipo_id, 0):
            raise StockInsuficiente(
                f"No se puede: ya se vendieron cubetas {nombres[tipo_id]} que dependen de este registro "
                f"y quedarían {-ahora} vendidas de más. Primero ajusta o elimina esas ventas.")


def tipos_para_vender(venta=None):
    """
    Tipos que se pueden elegir en una venta, cada uno con su stock y su precio de lista.
    Se muestran los tipos vigentes (A, AA, AAA, Jumbo: los activos de la página de precios).
    Al editar una venta antigua también aparece su propio tipo (por ejemplo 'Sin clasificar'),
    y su stock incluye las cubetas que ella ya tenía.
    """
    stock = stock_por_tipo()
    lista = []
    for t in TipoCubeta.objects.all():
        disponible = stock.get(t.id, 0)
        es_actual = venta is not None and venta.tipo_id == t.id
        if es_actual:
            disponible += venta.cantidad_cubetas
        if t.activo or es_actual:
            lista.append({
                'tipo': t,
                'stock': disponible,
                'precio': int(t.precio),
                'precio_form': formato_cop(t.precio) if t.precio > 0 else 'precio libre',
            })
    return lista


@login_required
def registrar_venta(request):
    hoy = timezone.localdate()
    error_manual = None
    form = VentaForm(initial={'fecha': hoy})

    if request.method == 'POST':
        # INTEGRACIÓN: formulario + bloqueo de stock (Andrés) con tipo de cubeta (Johan)
        with transaction.atomic():
            bloquear_stock_huevos()
            form = VentaForm(request.POST)
            pago_texto = request.POST.get('pago_ahora', '').strip()

            if guardar_venta(form, request.user, pago_texto):
                venta = form.instance
                cliente = venta.cliente
                palabra = 'cubeta' if venta.cantidad_cubetas == 1 else 'cubetas'
                mensaje = (f'Venta registrada: {venta.cantidad_cubetas} {palabra} {venta.tipo.nombre}. '
                           f'Total: {formato_cop(venta.total)}.')

                pago = leer_pago(pago_texto)
                if pago > 0:
                    mensaje += f' Pagó {formato_cop(pago)}.'

                if cliente.deuda > 0:
                    mensaje += f' {cliente.nombre} debe ahora {formato_cop(cliente.deuda)}.'
                else:
                    mensaje += f' {cliente.nombre} está al día.'

                messages.success(request, mensaje)
                return redirect('registrar_venta')

    # Tipos de cubeta con su stock y precio de lista (Johan)
    tipos_venta = tipos_para_vender()

    # Calcular stock disponible
    total_producido = RegistroProduccion.objects.aggregate(
        total=Sum('cantidad_cubetas')
    )['total'] or 0

    total_vendido = Venta.objects.aggregate(
        total=Sum('cantidad_cubetas')
    )['total'] or 0

    stock_disponible = total_producido - total_vendido

    # Calcular ingresos del día
    ingresos_hoy = Venta.objects.filter(fecha=hoy).aggregate(
        total=Sum('total')
    )['total'] or 0

    # Calcular lo cobrado hoy
    cobrado_hoy = Abono.objects.filter(fecha=hoy).aggregate(
        total=Sum('monto')
    )['total'] or 0

    # Calcular cuentas pendientes de cobro
    vendido_x_cliente = dict(
        Venta.objects.order_by().values_list('cliente').annotate(
            t=Sum('total')
        )
    )

    abonado_x_cliente = dict(
        Abono.objects.order_by().values_list('cliente').annotate(
            t=Sum('monto')
        )
    )

    por_cobrar = sum(
        max(t - abonado_x_cliente.get(c, 0), 0)
        for c, t in vendido_x_cliente.items()
    )

    # Consultar ventas y paginación
    ventas_qs = Venta.objects.select_related('cliente', 'tipo').order_by('-fecha', '-id')

    # Filtro por clasificación (Jeffry). Se mira el tipo de cubeta y también la
    # clasificación guardada, para que las ventas antiguas no se pierdan del filtro.
    filtros_clasificacion = [*ClasificacionHuevo.choices, ('sin_clasificar', NOMBRE_SIN_CLASIFICAR)]
    filtro = request.GET.get('clasificacion', '')
    if filtro == 'sin_clasificar':
        ventas_qs = ventas_qs.filter(tipo__nombre=NOMBRE_SIN_CLASIFICAR, clasificacion='')
    elif filtro in ClasificacionHuevo.values:
        ventas_qs = ventas_qs.filter(Q(tipo__nombre=filtro) | Q(clasificacion=filtro))
    else:
        filtro = ''

    paginator = Paginator(ventas_qs, 5)
    ventas = paginator.get_page(request.GET.get('page'))

    rango_paginas = paginator.get_elided_page_range(
        ventas.number,
        on_each_side=1,
        on_ends=1
    )

    # Formatear valores
    ingresos_hoy = formato_cop(ingresos_hoy)

    for v in ventas:
        v.total_form = formato_cop(v.total)
        v.precio_form = formato_cop(v.precio_unitario)

    # Mostrar plantilla
    return render(request, 'venta.html', {
        'form': form,
        'hoy': hoy,
        'ventas': ventas,
        'error_manual': error_manual,
        'stock_disponible': stock_disponible,
        'tipos_venta': tipos_venta,
        'tipo_elegido': request.POST.get('tipo', ''),
        'ingresos_hoy': ingresos_hoy,
        'cobrado_hoy': formato_cop(cobrado_hoy),
        'por_cobrar': formato_cop(por_cobrar),
        'hay_por_cobrar': por_cobrar > 0,
        'clientes': Cliente.objects.all(),
        'rango_paginas': rango_paginas,
        'filtros_clasificacion': filtros_clasificacion,
        'filtro_clasificacion': filtro,
        'filtros': '&' + urlencode({'clasificacion': filtro}) if filtro else '',
    })


@login_required
def editar_venta(request, pk):
    # INTEGRACIÓN: formulario + bloqueo de stock (Andrés) con tipo de cubeta (Johan)
    if request.method == 'POST':
        with transaction.atomic():
            bloquear_stock_huevos()
            venta = get_object_or_404(Venta, pk=pk)
            form = VentaForm(request.POST, instance=venta)
            if guardar_venta(form, request.user):
                messages.success(request, 'Venta actualizada correctamente.')
                return redirect('registrar_venta')
        # Si hubo errores, se recarga la venta tal como está guardada
        venta = get_object_or_404(Venta, pk=pk)
    else:
        venta = get_object_or_404(Venta, pk=pk)
        form = VentaForm(instance=venta)

    # Para su propio tipo, el stock incluye las cubetas que esta venta ya tenía (Johan)
    tipos_venta = tipos_para_vender(venta)

    return render(request, 'venta_editar.html', {
        'form': form,
        'venta': venta,
        'clientes': Cliente.objects.all(),
        'hoy': timezone.localdate(),
        'tipos_venta': tipos_venta,
        'tipo_elegido': request.POST.get('tipo') or str(venta.tipo_id),
    })


@solo_administrador('registrar_venta')
def eliminar_venta(request, pk):
    venta = get_object_or_404(Venta, pk=pk)
    if request.method == 'POST':
        with transaction.atomic():
            bloquear_stock_huevos()
            venta = get_object_or_404(Venta, pk=pk)
            # Antes, el pago hecho al momento de la venta quedaba suelto y el cliente aparecía con saldo a favor
            pago = pago_de_la_venta(venta)
            if pago:
                pago.delete()
            venta.delete()
        messages.success(request, 'Venta eliminada' + (f' junto con su pago de {formato_cop(pago.monto)}.' if pago else '.'))
        return redirect('registrar_venta')

    venta.total_form = f"{int(venta.total):,}".replace(",", ".")
    pago = pago_de_la_venta(venta)
    return render(request, 'venta_eliminar.html', {'venta': venta, 'pago': pago,
                                                   'pago_form': formato_cop(pago.monto) if pago else ''})


#(ALIMENTO ANDRRES)

def formato_cop(valor):
    """Formatea un número como moneda colombiana: 200000 -> $200.000"""
    if valor is None:
        return "$0"
    try:
        return "${:,.0f}".format(float(valor)).replace(",", ".")
    except (ValueError, TypeError):
        return "$0"

def leer_decimal_co(texto):
    """Lee números escritos a la colombiana o enviados por el navegador:
    "85.000" -> 85000, "85.000,5" -> 85000.5, "40.5" -> 40.5, "40,5" -> 40.5.
    Devuelve Decimal (antes float: el costo total podía quedar con centavos de redondeo)."""
    return convertir_numero(texto)   # regla común: ver numeros.py


def validar_alimento(post):
    """Valida el formulario de ingreso de alimento (registrar y editar usan la misma regla).
    Devuelve (datos_limpios, None) o (None, mensaje_de_error)."""
    tipo = post.get('tipo', '').strip()
    cantidad = post.get('cantidad_bultos', '').strip()
    kilos = post.get('kilos_por_bulto', '').strip()
    costo = post.get('costo_unitario', '').strip()
    proveedor = post.get('proveedor', '').strip()

    if not tipo:
        return None, "Debes seleccionar un tipo de alimento."
    if tipo not in dict(Alimento.TIPOS):
        return None, "El tipo de alimento elegido no es válido."
    if not cantidad:
        return None, "La cantidad de bultos es obligatoria."
    if not (cantidad.isascii() and cantidad.isdigit()):
        return None, "La cantidad debe ser un número entero."
    cantidad = int(cantidad)
    if cantidad <= 0:
        return None, "La cantidad debe ser mayor a cero."
    if cantidad > 100000:   # un número gigante hacía fallar la base de datos (error 500)
        return None, "La cantidad de bultos es demasiado grande."

    if not kilos:
        return None, "Los kilos por bulto son obligatorios."
    try:
        kilos = leer_decimal_co(kilos)
    except ValueError:
        return None, "Los kilos deben ser un número válido."
    if kilos <= 0:
        return None, "Los kilos por bulto deben ser mayores a cero."
    if kilos > Decimal('999.99'):
        return None, "Los kilos por bulto no pueden pasar de 999,99."

    if not costo:
        return None, "El costo unitario es obligatorio."
    try:
        costo = leer_decimal_co(costo)
    except ValueError:
        return None, "El costo debe ser un número válido."
    if costo != costo.to_integral_value():
        return None, 'Ingresa el costo unitario en pesos colombianos enteros.'
    if costo <= 0:
        return None, "El costo debe ser mayor a cero."
    if costo > Decimal('99999999'):
        return None, "El costo unitario es demasiado alto."

    if not proveedor:
        return None, "El nombre del proveedor es obligatorio."
    if len(proveedor) > 150:
        return None, "El nombre del proveedor no puede pasar de 150 caracteres."

    return {'tipo': tipo, 'cantidad_bultos': cantidad, 'kilos_por_bulto': kilos.quantize(Decimal('0.01')),
            'costo_unitario': costo.quantize(Decimal('0.01')), 'proveedor': proveedor}, None

@login_required
def registrar_alimento(request):
    form = AlimentoForm()
    error_manual = None

    if request.method == 'POST':
        form = AlimentoForm(request.POST)

        datos, error_manual = validar_alimento(request.POST)

        # Si todo está bien, guardar
        if error_manual is None:
            alimento = Alimento(**datos, registrado_por=request.user)
            alimento.save()
            messages.success(request, f'Ingreso registrado. Costo total: {formato_cop(alimento.costo_total)}')
            return redirect('registrar_alimento')

    # Calcular el stock por tipo (suma de todos los registros)
    stock_por_tipo = []
    for codigo, nombre in Alimento.TIPOS:
        registros = Alimento.objects.filter(tipo=codigo)
        total_bultos = stock_alimento(codigo)
        costo_total = registros.aggregate(Sum('costo_total'))['costo_total__sum'] or 0
        ultimo = registros.order_by('-fecha').first()
        proveedor_ultimo = ultimo.proveedor if ultimo else 'Sin registrar'

        if total_bultos > 0:
            stock_por_tipo.append({
                'tipo': nombre,
                'total_bultos': total_bultos,
                'costo_total': costo_total,
                'proveedor': proveedor_ultimo,
            })

    # Historial paginado (5 por página)
    historial_qs = Alimento.objects.all().order_by('-fecha', '-id')
    paginator = Paginator(historial_qs, 5)
    historial = paginator.get_page(request.GET.get('page'))
    rango_paginas = paginator.get_elided_page_range(
        historial.number, on_each_side=1, on_ends=1
    )

        # Cálculo del total invertido por período
    total_invertido = None
    fecha_desde = request.GET.get('fecha_desde', '').strip()
    fecha_hasta = request.GET.get('fecha_hasta', '').strip()

    if fecha_desde and fecha_hasta:
        try:
            consulta = Alimento.objects.filter(
                fecha__gte=fecha_desde,
                fecha__lte=fecha_hasta
            )
            total_invertido = consulta.aggregate(Sum('costo_total'))['costo_total__sum'] or 0
        except Exception:
            total_invertido = None

    if total_invertido is not None:
        total_invertido = formato_cop(total_invertido)

    # Para conservar el filtro de fechas al cambiar de página
    parametros = {k: v for k, v in (('fecha_desde', fecha_desde), ('fecha_hasta', fecha_hasta)) if v}
    filtros = '&' + urlencode(parametros) if parametros else ''

    # Formatear costos solo de los registros de la página actual
    for a in historial:
        a.costo_unit_form = formato_cop(a.costo_unitario)
        a.costo_total_form = formato_cop(a.costo_total)

    for s in stock_por_tipo:
        s['costo_total_form'] = formato_cop(s['costo_total'])

    return render(request, 'alimento.html', {
        'form': form,
        'stock_por_tipo': stock_por_tipo,
        'historial': historial,
        'rango_paginas': rango_paginas,
        'total_registros': paginator.count,
        'filtros': filtros,
        'error_manual': error_manual,
        'total_invertido': total_invertido,
        'fecha_desde': fecha_desde,
        'fecha_hasta': fecha_hasta,
    })

@login_required
def editar_alimento(request, pk):
    alimento = get_object_or_404(Alimento, pk=pk)
    form = AlimentoForm(instance=alimento)
    error_manual = None

    if request.method == 'POST':
        form = AlimentoForm(request.POST, instance=alimento)
        datos, error_manual = validar_alimento(request.POST)

        if error_manual is None:
            for campo, valor in datos.items():
                setattr(alimento, campo, valor)
            alimento.save()
            messages.success(request, 'Ingreso actualizado correctamente.')
            return redirect('registrar_alimento')
            
    alimento.costo_form = f"{int(alimento.costo_unitario):,}".replace(",", ".")

    return render(request, 'alimento_editar.html', {
        'form': form,
        'alimento': alimento,
        'error_manual': error_manual,
    })


@solo_administrador('registrar_alimento')
def eliminar_alimento(request, pk):
    alimento = get_object_or_404(Alimento, pk=pk)
    if request.method == 'POST':
        alimento.delete()
        messages.success(request, 'Ingreso eliminado.')
        return redirect('registrar_alimento')

    return render(request, 'alimento_eliminar.html', {'alimento': alimento})

# INVENTARIO Y ALERTAS DE STOCK (JHON)

@login_required
def inventario(request):
    if request.method == 'POST':
        form = InventarioForm(request.POST)

        if form.is_valid():
            datos = form.save(commit=False)

            # Reutilizar el inventario existente del mismo tipo
            inventario_existente = Inventario.objects.filter(
                tipo=datos.tipo
            ).first()

            if inventario_existente:
                if datos.tipo == 'alimento':
                    # El stock de alimento es automático: solo se edita el mínimo
                    inventario_existente.stock_minimo = datos.stock_minimo
                else:
                    inventario_existente.stock_actual = datos.stock_actual
                    inventario_existente.stock_minimo = datos.stock_minimo
                inventario_existente.save()
                inventario_guardado = inventario_existente
            else:
                # Antes este caso daba error 500 (inventario_guardado sin definir) en una base nueva.
                if datos.tipo == 'alimento':
                    datos.stock_actual = 0   # se calcula con Alimento - Consumo, no se escribe a mano
                datos.save()
                inventario_guardado = datos
                if datos.tipo == 'alimento':
                    from .models import sincronizar_inventario_alimento
                    sincronizar_inventario_alimento()
                    inventario_guardado.refresh_from_db()
            inventario_guardado.verificar_alerta()

            if inventario_guardado.stock_bajo:
                messages.warning(
                    request,
                    f"⚠️ Stock bajo de "
                    f"{inventario_guardado.get_tipo_display()}: "
                    f"{inventario_guardado.stock_actual}. "
                    f"Mínimo: {inventario_guardado.stock_minimo}."
                )
            else:
                messages.success(
                    request,
                    f"Inventario de "
                    f"{inventario_guardado.get_tipo_display()} "
                    f"actualizado correctamente."
                )

            return redirect('inventario')
    else:
        form = InventarioForm()

    inventarios = Inventario.objects.all()
    alertas = AlertaStock.objects.filter(activa=True)

    poblacion_por_etapa = [
        {'codigo': c, 'nombre': n, 'cantidad': poblacion_etapa(c)}
        for c, n in Lote.ETAPAS
    ]
    # Los lotes que no tienen etapa también son gallinas vivas: se muestran aparte
    # (solo si existen) para que el total general no las deje por fuera.
    sin_etapa = sum(max(l.aves_vivas, 0) for l in Lote.con_muertes().filter(Q(etapa__isnull=True) | Q(etapa='')))
    if sin_etapa:
        poblacion_por_etapa.append({'codigo': '', 'nombre': 'Sin etapa asignada', 'cantidad': sin_etapa})
    total_gallinas = sum(p['cantidad'] for p in poblacion_por_etapa)
    lotes = Lote.con_muertes().order_by('nombre')   # una consulta, no una por lote

    return render(
        request,
        'inventario.html',
        {
            'form': form,
            'inventarios': inventarios,
            'alertas': alertas,
            'poblacion_por_etapa': poblacion_por_etapa,
            'total_gallinas': total_gallinas,
            'lotes': lotes,
            'etapas': Lote.ETAPAS,
        }
    )


# AGREGAR BULTOS AL INVENTARIO
@login_required
def agregar_bultos(request):
    if request.method == 'POST':
        form = AgregarBultosForm(request.POST)

        if form.is_valid():
            tipo = form.cleaned_data['tipo']
            cantidad = form.cleaned_data['cantidad']

            if tipo == 'alimento':
                messages.info(
                    request,
                    'Los bultos de alimento se registran en el módulo Alimento '
                    '(Registrar ingreso). El inventario se actualiza solo.'
                )
                return redirect('registrar_alimento')

            inventario_obj = Inventario.objects.filter(
                tipo=tipo
            ).first()

            if inventario_obj:
                inventario_obj.stock_actual += cantidad
                inventario_obj.save()
                inventario_obj.verificar_alerta()

                messages.success(
                    request,
                    f'Se agregaron {cantidad} unidades al inventario. '
                    f'Stock actual: {inventario_obj.stock_actual}.'
                )
            else:
                messages.error(
                    request,
                    'Primero debes registrar ese tipo de insumo en el inventario.'
                )

            return redirect('inventario')

    else:
        form = AgregarBultosForm()

    return render(
        request,
        'agregar_bultos.html',
        {'form': form}
    )



# GASTOS OPERATIVOS ANDRES

def formato_numero(valor):
    if valor is None:
        return "0"
    try:
        return "{:,.0f}".format(float(valor)).replace(",", ".")
    except (ValueError, TypeError):
        return "0"

def validar_gasto(post):
    """Valida el formulario de gastos (registrar y editar usan la misma regla).
    Devuelve (datos_limpios, None) o (None, mensaje_de_error)."""
    categoria = post.get('categoria', '').strip()
    descripcion = post.get('descripcion', '').strip()
    monto = post.get('monto', '').strip()
    if not categoria:
        return None, "Debes seleccionar una categoría."
    if categoria not in dict(GastoOperativo.CATEGORIAS):
        return None, "La categoría elegida no es válida."
    if not descripcion:
        return None, "La descripción es obligatoria."
    if len(descripcion) > 200:
        return None, "La descripción no puede pasar de 200 caracteres."
    if not monto:
        return None, "El monto es obligatorio."
    try:
        monto = leer_decimal_co(monto)
    except ValueError:
        return None, "El monto debe ser un número válido."
    if monto != monto.to_integral_value():
        return None, 'Ingresa el monto en pesos colombianos enteros.'
    if monto <= 0:
        return None, "El monto debe ser mayor a cero."
    if monto > Decimal('9999999999'):
        return None, "El monto es demasiado alto."
    return {'categoria': categoria, 'descripcion': descripcion, 'monto': monto.quantize(Decimal('0.01'))}, None


@login_required
def registrar_gasto(request):
    form = GastoOperativoForm()
    error_manual = None

    if request.method == 'POST':
        form = GastoOperativoForm(request.POST)

        datos, error_manual = validar_gasto(request.POST)

        if error_manual is None:
            gasto = GastoOperativo(**datos, registrado_por=request.user)
            gasto.save()
            monto_bonito = formato_numero(gasto.monto)
            messages.success(request, f'Gasto registrado. Monto: ${monto_bonito}')
            return redirect('registrar_gasto')

    hoy = timezone.localdate()
    gastos_mes = GastoOperativo.objects.filter(
        fecha__year=hoy.year,
        fecha__month=hoy.month
    ).aggregate(total=Sum('monto'))['total'] or 0

    gastos_totales = GastoOperativo.objects.aggregate(
        total=Sum('monto')
    )['total'] or 0

    costo_alimento_mes = Alimento.objects.filter(
        fecha__year=hoy.year,
        fecha__month=hoy.month
    ).aggregate(total=Sum('costo_total'))['total'] or 0

    cubetas_producidas = RegistroProduccion.objects.filter(
        fecha__year=hoy.year,
        fecha__month=hoy.month
    ).aggregate(total=Sum('cantidad_cubetas'))['total'] or 0

    costo_total_mes = gastos_mes + costo_alimento_mes
    if cubetas_producidas > 0:
        costo_por_cubeta = costo_total_mes / cubetas_producidas
    else:
        costo_por_cubeta = 0

    # --- PAGINACIÓN ---
    gastos_list = GastoOperativo.objects.all().order_by('-fecha', '-id')
    paginator = Paginator(gastos_list, 5)
    page_number = request.GET.get('page')
    gastos = paginator.get_page(page_number)

    for gasto in gastos:
        gasto.monto_form = formato_numero(gasto.monto)    

    gastos_mes_form = formato_numero(gastos_mes)
    gastos_totales_form = formato_numero(gastos_totales)

    return render(request, 'gasto.html', {
        'form': form,
        'gastos': gastos,
        'error_manual': error_manual,
        'gastos_mes': gastos_mes_form,
        'gastos_totales': gastos_totales_form,
        'costo_alimento_mes': costo_alimento_mes,
        'cubetas_producidas': cubetas_producidas,
        'costo_total_mes': costo_total_mes,
        'costo_por_cubeta': costo_por_cubeta,
    })

@login_required
def editar_gasto(request, pk):
    gasto = get_object_or_404(GastoOperativo, pk=pk)
    error_manual = None

    if request.method == 'POST':
        datos, error_manual = validar_gasto(request.POST)

        if error_manual is None:
            for campo, valor in datos.items():
                setattr(gasto, campo, valor)
            gasto.save()
            messages.success(request, 'Gasto actualizado correctamente.')
            return redirect('registrar_gasto')
        else:
            form = GastoOperativoForm(request.POST, instance=gasto)
    else:
        form = GastoOperativoForm(instance=gasto)

    gasto.monto_form = f"{int(gasto.monto):,}".replace(",", ".")

    return render(request, 'gasto_editar.html', {
        'form': form,
        'gasto': gasto,
        'error_manual': error_manual,
    })


@solo_administrador('registrar_gasto')
def eliminar_gasto(request, pk):
    gasto = get_object_or_404(GastoOperativo, pk=pk)

    if request.method == 'POST':
        gasto.delete()
        messages.success(request, 'Gasto eliminado.')
        return redirect('registrar_gasto')

    gasto.monto_form = f"{int(gasto.monto):,}".replace(",", ".")

    return render(request, 'gasto_eliminar.html', {'gasto': gasto})

#JOHAN descargar reporte EXCEL
def importe_en_pesos(campo):
    return Cast(Round(campo), BigIntegerField())


def pesos_excel(valor):
    return int(valor.to_integral_value(rounding=ROUND_HALF_UP))


@login_required
@transaction.atomic
def descargar_reporte_excel(request):
    # Año del reporte: el actual, o ?anio=2025 en la URL
    anio_actual = timezone.localdate().year
    try:
        anio = int(request.GET.get('anio', anio_actual))
        if not 1 <= anio <= 9999:
            raise ValueError
    except ValueError:
        anio = anio_actual
 
    def por_mes(queryset, campo):
        datos = (queryset.filter(fecha__year=anio)
                 .annotate(mes=ExtractMonth('fecha'))
                 .values('mes')
                 .annotate(suma=Sum(campo)))
        return {d['mes']: d['suma'] or 0 for d in datos}
 
    ventas_mes = por_mes(Venta.objects, importe_en_pesos('total'))
    gastos_operativos_mes = por_mes(GastoOperativo.objects, importe_en_pesos('monto'))
    alimento_mes = por_mes(Alimento.objects, importe_en_pesos('costo_total'))
    gastos_mes = {
        mes: gastos_operativos_mes.get(mes, 0) + alimento_mes.get(mes, 0)
        for mes in gastos_operativos_mes.keys() | alimento_mes.keys()
    }
    huevos_mes = por_mes(RegistroProduccion.objects, 'cantidad_huevos')
 
    # Bultos de alimento por mes (columnas "Compra" y "Consumo").
    # Ajusta el nombre del modelo y el campo según lo que usó tu compañero:
    #   compra_bultos = por_mes(IngresoAlimento.objects, 'cantidad_bultos')
    #   consumo_bultos = por_mes(ConsumoAlimento.objects, 'cantidad_bultos')
    # Bultos comprados y consumidos por mes
    compra_bultos = por_mes(Alimento.objects, 'cantidad_bultos')
    consumo_bultos = por_mes(RegistroConsumo.objects, 'bultos_consumidos')
 
    producciones = [(r.fecha, r.cantidad_huevos, r.cantidad_huevos_rotos, r.cantidad_cubetas)
                    for r in RegistroProduccion.objects.filter(fecha__year=anio).order_by('fecha')]
    ventas = [(v.fecha, v.cliente.nombre, v.cantidad_cubetas, pesos_excel(v.precio_unitario), pesos_excel(v.total))
              for v in Venta.objects.filter(fecha__year=anio).select_related('cliente').order_by('fecha')]
    gastos = [(g.fecha, g.get_categoria_display(), g.descripcion, pesos_excel(g.monto))
              for g in GastoOperativo.objects.filter(fecha__year=anio).order_by('fecha')]
 
    compras = Alimento.objects.filter(fecha__year=anio).order_by('fecha')
    alimentos = [(compra.fecha, compra.get_tipo_display(), compra.cantidad_bultos,
                  pesos_excel(compra.costo_unitario), pesos_excel(compra.costo_total)) for compra in compras]

    gastos.extend((a.fecha, 'Alimento (compra)', a.get_tipo_display(), pesos_excel(a.costo_total))
                  for a in compras)
    gastos.sort(key=lambda fila: fila[0])

    contenido = construir_reporte(anio, ventas_mes, gastos_mes, huevos_mes,
                                  producciones, ventas, gastos,
                                  compra_bultos, consumo_bultos, alimentos=alimentos)
 
    respuesta = HttpResponse(
        contenido,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    respuesta['Content-Disposition'] = f'attachment; filename="reporte_galpon_{anio}.xlsx"'
    return respuesta

#JOHAN CLIENTES
@login_required
def registrar_cliente(request):
    error_manual = None

    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        telefono = request.POST.get('telefono', '').strip()

        if not nombre:
            error_manual = "El nombre del cliente es obligatorio."
        elif len(nombre) > 100:   # mismos límites que el registro rápido de clientes
            error_manual = "El nombre no puede pasar de 100 caracteres."
        elif len(telefono) > 20:
            error_manual = "El teléfono no puede pasar de 20 caracteres."
        elif Cliente.objects.filter(nombre__iexact=nombre).exists():
            error_manual = "Ese cliente ya está registrado."
        else:
            Cliente.objects.create(nombre=nombre, telefono=telefono)
            messages.success(request, 'Cliente registrado correctamente.')
            return redirect('registrar_cliente')

    # Búsqueda: ?q=texto (por nombre o teléfono)
    busqueda = request.GET.get('q', '').strip()
    clientes_qs = Cliente.objects.all()
    if busqueda:
        clientes_qs = clientes_qs.filter(
            Q(nombre__icontains=busqueda) | Q(telefono__icontains=busqueda)
        )

    # Paginación: 5 clientes por página
    paginator = Paginator(clientes_qs, 5)
    clientes = paginator.get_page(request.GET.get('page'))
    rango_paginas = paginator.get_elided_page_range(clientes.number, on_each_side=1, on_ends=1)

    # Resumen de cada cliente de la página (con formato de pesos)
    for c in clientes:
        comprado = c.total_comprado
        pagado = c.total_pagado
        deuda = comprado - pagado
        c.cubetas = c.cubetas_compradas
        c.comprado_form = formato_cop(comprado)
        c.pagado_form = formato_cop(pagado)
        c.debe = deuda > 0
        c.a_favor = deuda < 0
        c.deuda_form = formato_cop(abs(deuda))

    # Para que la búsqueda no se pierda al cambiar de página
    filtros = '&' + urlencode({'q': busqueda}) if busqueda else ''

    return render(request, 'cliente.html', {
        'clientes': clientes,
        'rango_paginas': rango_paginas,
        'busqueda': busqueda,
        'filtros': filtros,
        'error_manual': error_manual,
    })

@login_required
@require_POST
def crear_cliente_rapido(request):
    nombre = request.POST.get('nombre', '').strip()
    telefono = request.POST.get('telefono', '').strip()

    if not nombre:
        return JsonResponse({'ok': False, 'error': 'El nombre del cliente es obligatorio.'}, status=400)
    if len(nombre) > 100:
        return JsonResponse({'ok': False, 'error': 'El nombre no puede pasar de 100 caracteres.'}, status=400)
    if len(telefono) > 20:
        return JsonResponse({'ok': False, 'error': 'El teléfono no puede pasar de 20 caracteres.'}, status=400)

    existente = Cliente.objects.filter(nombre__iexact=nombre).first()
    if existente:
        return JsonResponse({'ok': True, 'id': existente.id, 'nombre': existente.nombre, 'ya_existia': True})

    cliente = Cliente.objects.create(nombre=nombre, telefono=telefono)
    return JsonResponse({'ok': True, 'id': cliente.id, 'nombre': cliente.nombre, 'ya_existia': False})

# VACUNACIÓN (JEFFRY - HU-005)
@login_required
def vacunacion_lista(request):
    todos = RegistroVacunacion.objects.select_related('lote', 'registrado_por').order_by('-fecha_aplicacion', '-id')
    # Paginado (20 por página): con miles de registros la página pesaba 2 MB y tardaba 1,6 s
    paginator = Paginator(todos, 20)
    registros = paginator.get_page(request.GET.get('page'))
    
    # NUEVO: Calcular totales globales de inventario
    from .models import Lote
    # Dos consultas en lugar de una por lote: vivas = iniciales - todas las muertes
    total_inicial_global = Lote.objects.aggregate(t=Sum('cantidad_inicial'))['t'] or 0
    total_actual_global = total_inicial_global - (RegistroMortalidad.objects.aggregate(t=Sum('cantidad'))['t'] or 0)
    
    # NUEVO: Calcular total de dosis aplicadas
    total_vacunadas_global = todos.aggregate(Sum('gallinas_vacunadas'))['gallinas_vacunadas__sum'] or 0
    
    # NUEVO: Calcular cuántas faltan por vacunar
    gallinas_sin_vacunar = max(0, total_actual_global - total_vacunadas_global)

    return render(request, 'vacunacion.html', {
        'registros': registros,
        'rango_paginas': paginator.get_elided_page_range(registros.number, on_each_side=1, on_ends=1),
        'total_inicial_global': total_inicial_global,
        'total_actual_global': total_actual_global,
        'total_vacunadas_global': total_vacunadas_global,
        'gallinas_sin_vacunar': gallinas_sin_vacunar,
    })

@login_required
def vacunacion_registrar(request):
    if request.method == 'POST':
        form = RegistroVacunacionForm(request.POST)
        if form.is_valid():
            registro = form.save(commit=False)
            registro.registrado_por = request.user
            
            # ✅ CRITERIO 3: Mostrar advertencia si es parcial
            if hasattr(form, 'add_warning'):
                messages.warning(request, form.add_warning)
            
            registro.save()
            
            # ✅ CRITERIO 2: Alerta de refuerzo (simulada en el mensaje)
            if registro.requiere_refuerzo:
                messages.info(request, f"Se ha agendado un refuerzo para el {registro.fecha_proximo_refuerzo}.")
                
            # ✅ CRITERIO 1: Mensaje de éxito
            messages.success(request, 'Registro de vacunación guardado exitosamente.')
            return redirect('vacunacion_lista')
    else:
        form = RegistroVacunacionForm(initial={'fecha_aplicacion': timezone.localdate()})

    return render(request, 'vacunacion_registrar.html', {'form': form})


@login_required
def vacunacion_editar(request, pk):
    registro = get_object_or_404(RegistroVacunacion, pk=pk)
    
    if request.method == 'POST':
        form = RegistroVacunacionForm(request.POST, instance=registro)
        if form.is_valid():
            form.save()
            messages.success(request, 'Registro de vacunación actualizado correctamente.')
            return redirect('vacunacion_lista')
    else:
        form = RegistroVacunacionForm(instance=registro)

    
    return render(request, 'vacunacion_editar.html', {'form': form, 'registro': registro})


@solo_administrador('vacunacion_lista')
def vacunacion_eliminar(request, pk):
    registro = get_object_or_404(RegistroVacunacion, pk=pk)
    
    if request.method == 'POST':
        registro.delete()
        messages.success(request, 'Registro de vacunación eliminado.')
        return redirect('vacunacion_lista')

    
    return render(request, 'vacunacion_eliminar.html', {'registro': registro})

def formato_pesos(valor):
    return f'{valor:,}'.replace(',', '.')


@login_required
@transaction.atomic
def reporte_rentabilidad(request):
    hoy = timezone.localdate()
    context = {
        'fecha_inicio': request.GET.get('fecha_inicio', hoy.replace(day=1).isoformat()),
        'fecha_fin': request.GET.get('fecha_fin', hoy.isoformat()),
    }

    if 'fecha_inicio' not in request.GET and 'fecha_fin' not in request.GET:
        return render(request, 'reporte_rentabilidad.html', context)

    try:
        inicio = date.fromisoformat(request.GET.get('fecha_inicio', ''))
        fin = date.fromisoformat(request.GET.get('fecha_fin', ''))
    except ValueError:
        context['error_fechas'] = 'Ingresa una fecha inicial y una fecha final v?lidas.'
        return render(request, 'reporte_rentabilidad.html', context)

    if inicio > fin:
        context['error_fechas'] = 'La fecha inicial no puede ser posterior a la fecha final.'
        return render(request, 'reporte_rentabilidad.html', context)

    periodo = (inicio, fin)
    compras = Alimento.objects.filter(fecha__range=periodo).aggregate(
        costo=Sum(importe_en_pesos('costo_total'), default=0),
        bultos=Sum('cantidad_bultos', default=0),
    )
    gastos = GastoOperativo.objects.filter(fecha__range=periodo).aggregate(
        total=Sum(importe_en_pesos('monto'), default=0)
    )['total']
    ingresos = Venta.objects.filter(fecha__range=periodo).aggregate(
        total=Sum(importe_en_pesos('total'), default=0)
    )['total']
    produccion = RegistroProduccion.objects.filter(fecha__range=periodo).aggregate(
        huevos=Sum('cantidad_huevos', default=0),
        rotos=Sum('cantidad_huevos_rotos', default=0),
        cubetas=Sum('cantidad_cubetas', default=0),
    )
    consumo = RegistroConsumo.objects.filter(fecha__range=periodo).aggregate(
        bultos=Sum('bultos_consumidos', default=0)
    )['bultos']
    dosis = RegistroVacunacion.objects.filter(fecha_aplicacion__range=periodo).aggregate(
        total=Sum('gallinas_vacunadas', default=0)
    )['total']

    costos = compras['costo'] + gastos
    margen = ingresos - costos
    context.update({
        'generado': True,
        'fecha_inicio': inicio.isoformat(),
        'fecha_fin': fin.isoformat(),
        'costo_alimento': formato_pesos(compras['costo']),
        'costo_gastos': formato_pesos(gastos),
        'total_insumos': formato_pesos(costos),
        'ingresos_ventas': formato_pesos(ingresos),
        'margen': formato_pesos(margen),
        'es_rentable': margen > 0,
        'equilibrio': margen == 0,
        'produccion_huevos': produccion['huevos'],
        'huevos_rotos': produccion['rotos'],
        'cubetas_producidas': produccion['cubetas'],
        'bultos_comprados': compras['bultos'],
        'bultos_consumidos': f'{consumo:,.2f}'.translate(str.maketrans(',.', '.,')),
        'dosis_vacunas': dosis,
        'anio_excel': inicio.year if inicio.year == fin.year else None,
    })
    return render(request, 'reporte_rentabilidad.html', context)

@login_required
def detalle_cliente(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    hoy = timezone.localdate()
    error_abono = None
    error_fechas = None

    # Totales generales del cliente
    comprado = cliente.total_comprado
    pagado = cliente.total_pagado
    deuda = comprado - pagado

    # ---------- Registrar un abono (formulario) ----------
    if request.method == 'POST':
        monto_texto = request.POST.get('monto', '').strip()
        fecha_texto = request.POST.get('fecha', '').strip()
        nota = request.POST.get('nota', '').strip()

        monto = None
        fecha = None

        # Monto (mismo formato que el precio de las ventas: 50000 o 50.000)
        if not monto_texto:
            error_abono = "El monto del abono es obligatorio."
        else:
            try:
                monto = convertir_numero(monto_texto).quantize(Decimal('0.01'))
                if monto <= 0:
                    error_abono = "El monto debe ser mayor a cero."
            except (InvalidOperation, ValueError):
                error_abono = "El monto debe ser un número válido."

        # Fecha
        if error_abono is None:
            try:
                fecha = datetime.strptime(fecha_texto, '%Y-%m-%d').date()
                if fecha > hoy:
                    error_abono = "La fecha del abono no puede ser futura."
            except ValueError:
                error_abono = "La fecha del abono no es válida."

        # No se puede abonar más de lo que debe
        if error_abono is None and monto > deuda:
            error_abono = (f"El abono ({formato_cop(monto)}) supera lo que debe "
                           f"el cliente ({formato_cop(deuda)}).")

        # Nota
        if error_abono is None and len(nota) > 200:
            error_abono = "La nota no puede pasar de 200 caracteres."

        if error_abono is None:
            Abono.objects.create(
                cliente=cliente,
                fecha=fecha,
                monto=monto,
                nota=nota,
                registrado_por=request.user,
            )
            messages.success(request, f'Abono de {formato_cop(monto)} registrado.')
            return redirect('detalle_cliente', pk=cliente.pk)

    # ---------- Consulta por fechas (?desde=...&hasta=...) ----------
    desde = hasta = None
    try:
        desde_texto = request.GET.get('desde', '').strip()
        hasta_texto = request.GET.get('hasta', '').strip()
        if desde_texto:
            desde = datetime.strptime(desde_texto, '%Y-%m-%d').date()
        if hasta_texto:
            hasta = datetime.strptime(hasta_texto, '%Y-%m-%d').date()
    except ValueError:
        desde = hasta = None
        error_fechas = "Alguna de las fechas no es válida."

    if desde and hasta and desde > hasta:
        desde = hasta = None
        error_fechas = "La fecha «Desde» no puede ser posterior a la fecha «Hasta»."

    ventas_qs = cliente.ventas.select_related('tipo').order_by('-fecha', '-id')
    abonos_qs = cliente.abonos.select_related('registrado_por').order_by('-fecha', '-id')
    if desde:
        ventas_qs = ventas_qs.filter(fecha__gte=desde)
        abonos_qs = abonos_qs.filter(fecha__gte=desde)
    if hasta:
        ventas_qs = ventas_qs.filter(fecha__lte=hasta)
        abonos_qs = abonos_qs.filter(fecha__lte=hasta)

    # Resumen del período (solo si hay fechas elegidas)
    periodo = None
    if desde or hasta:
        periodo = {
            'cubetas': ventas_qs.aggregate(t=Sum('cantidad_cubetas'))['t'] or 0,
            'comprado': formato_cop(ventas_qs.aggregate(t=Sum('total'))['t']),
            'abonado': formato_cop(abonos_qs.aggregate(t=Sum('monto'))['t']),
        }

    # Para que las fechas no se pierdan al cambiar de página
    params = {}
    if desde:
        params['desde'] = desde.isoformat()
    if hasta:
        params['hasta'] = hasta.isoformat()
    filtros = '&' + urlencode(params) if params else ''

    # Dos tablas paginadas (5 por página), cada una con su propio ?page_...
    pag_ventas = Paginator(ventas_qs, 5)
    ventas = pag_ventas.get_page(request.GET.get('page_ventas'))
    rango_ventas = pag_ventas.get_elided_page_range(ventas.number, on_each_side=1, on_ends=1)

    pag_abonos = Paginator(abonos_qs, 5)
    abonos = pag_abonos.get_page(request.GET.get('page_abonos'))
    rango_abonos = pag_abonos.get_elided_page_range(abonos.number, on_each_side=1, on_ends=1)

    for v in ventas:
        v.precio_form = formato_cop(v.precio_unitario)
        v.total_form = formato_cop(v.total)
    for a in abonos:
        a.monto_form = formato_cop(a.monto)

    return render(request, 'cliente_detalle.html', {
        'cliente': cliente,
        'cubetas_total': cliente.cubetas_compradas,
        'comprado_form': formato_cop(comprado),
        'pagado_form': formato_cop(pagado),
        'deuda_form': formato_cop(abs(deuda)),
        'debe': deuda > 0,
        'a_favor': deuda < 0,
        'ventas': ventas,
        'rango_ventas': rango_ventas,
        'abonos': abonos,
        'rango_abonos': rango_abonos,
        'desde': desde.isoformat() if desde else '',
        'hasta': hasta.isoformat() if hasta else '',
        'desde_fecha': desde,
        'hasta_fecha': hasta,
        'periodo': periodo,
        'filtros': filtros,
        'error_fechas': error_fechas,
        'error_abono': error_abono,
        'fecha_form': request.POST.get('fecha') or hoy.strftime('%Y-%m-%d'),
        'hoy': hoy,
    })


@solo_administrador('registrar_cliente')
def eliminar_abono(request, pk):
    abono = get_object_or_404(Abono, pk=pk)
    cliente_pk = abono.cliente_id

    if request.method == 'POST':
        abono.delete()
        messages.success(request, 'Abono eliminado.')
        return redirect('detalle_cliente', pk=cliente_pk)

    abono.monto_form = formato_cop(abono.monto)
    deuda_despues = formato_cop(abono.cliente.deuda + abono.monto)
    return render(request, 'abono_eliminar.html', {
        'abono': abono,
        'deuda_despues': deuda_despues,
    })

@login_required
def registrar_gallinas_etapa(request):
    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        etapa = request.POST.get('etapa', '')
        cantidad = request.POST.get('cantidad', '').strip()

        if not nombre:
            messages.error(request, 'Escribe un nombre para el grupo de gallinas.')
        elif len(nombre) > 100:
            messages.error(request, 'El nombre del grupo no puede pasar de 100 caracteres.')
        elif etapa not in [c for c, _ in Lote.ETAPAS]:
            messages.error(request, 'Selecciona una etapa válida.')
        elif not (cantidad.isascii() and cantidad.isdigit()) or int(cantidad) <= 0:
            messages.error(request, 'La cantidad debe ser un número mayor a cero.')
        elif int(cantidad) > 1000000:   # un número gigante hacía fallar la base de datos (error 500)
            messages.error(request, 'La cantidad de gallinas es demasiado grande.')
        else:
            Lote.objects.create(
                nombre=nombre, etapa=etapa,
                cantidad_inicial=int(cantidad),
                fecha_ingreso=timezone.localdate(),
            )
            messages.success(request, f'Se registraron {cantidad} gallinas en etapa {etapa}.')
    return redirect('inventario')


@login_required
def mover_lote_etapa(request):
    if request.method != 'POST':
        return redirect('inventario')

    lote_id = request.POST.get('lote', '').strip()
    # Un id que no es un número entero (formulario manipulado) daba error 500 al consultar
    lote = Lote.objects.filter(pk=int(lote_id)).first() if lote_id.isascii() and lote_id.isdigit() else None
    etapa = request.POST.get('etapa', '')
    cantidad = request.POST.get('cantidad', '').strip()

    if lote is None:
        messages.error(request, 'Selecciona un grupo de gallinas.')
        return redirect('inventario')

    if etapa not in [c for c, _ in Lote.ETAPAS]:
        messages.error(request, 'Selecciona una etapa válida.')
        return redirect('inventario')

    if etapa == lote.etapa:
        messages.error(request, 'Ese grupo ya está en esa etapa.')
        return redirect('inventario')

    vivas = lote.aves_vivas
    if not cantidad:
        mover = vivas
    elif cantidad.isascii() and cantidad.isdigit() and 0 < int(cantidad) <= vivas:   # "²" daba error 500
        mover = int(cantidad)
    else:
        messages.error(request, f'La cantidad debe estar entre 1 y {vivas}.')
        return redirect('inventario')

    nombre_etapa = dict(Lote.ETAPAS)[etapa]

    if mover == vivas:
        # Se mueve el grupo completo
        lote.etapa = etapa
        lote.save()
    else:
        # Se separa una parte en un grupo nuevo; el total no cambia
        with transaction.atomic():
            lote.cantidad_inicial -= mover
            lote.save()
            Lote.objects.create(
                nombre=f'{lote.nombre} ({nombre_etapa})',
                etapa=etapa,
                cantidad_inicial=mover,
                fecha_ingreso=lote.fecha_ingreso,
            )

    messages.success(request, f'Se movieron {mover} gallinas de "{lote.nombre}" a {nombre_etapa}.')
    return redirect('inventario')