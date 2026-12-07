from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.contrib.auth.models import User
from django.db.models import Q
from decimal import Decimal
from django.db.models import Sum
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver

HUEVOS_POR_CUBETA = 30


class ClasificacionHuevo(models.TextChoices):
    A = 'A', 'A'
    AA = 'AA', 'AA'
    AAA = 'AAA', 'AAA'
    JUMBO = 'Jumbo', 'Jumbo'


CAMPOS_CLASIFICACION = {
    clasificacion: f'huevos_{clasificacion.lower()}'
    for clasificacion in ClasificacionHuevo
}


class ControlStockHuevos(models.Model):
    """Fila compartida para serializar movimientos de producción y ventas."""

# REGISTRO DE PRODUCCIÓN (JOHAN)

class RegistroProduccion(models.Model):
    fecha = models.DateField(default=timezone.localdate)
    cantidad_huevos = models.PositiveIntegerField()
    cantidad_cubetas = models.PositiveIntegerField()
    cantidad_huevos_rotos = models.PositiveIntegerField(default=0)
    huevos_a = models.PositiveIntegerField('A', default=0, blank=True)
    huevos_aa = models.PositiveIntegerField('AA', default=0, blank=True)
    huevos_aaa = models.PositiveIntegerField('AAA', default=0, blank=True)
    huevos_jumbo = models.PositiveIntegerField('Jumbo', default=0, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha']

    @property
    def cubetas_y_sobrantes(self):
        return [
            divmod(getattr(self, campo), HUEVOS_POR_CUBETA)
            for campo in CAMPOS_CLASIFICACION.values()
        ]

    def __str__(self):
        return f"Registro {self.fecha} - {self.cantidad_huevos} huevos / {self.cantidad_cubetas} cubetas"

# TIPOS DE CUBETA Y SUS PRECIOS (JOHAN)
class TipoCubeta(models.Model):
    nombre = models.CharField(max_length=30, unique=True)
    precio = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text="Precio de venta por cubeta")
    activo = models.BooleanField(default=True, help_text="Si está apagado, no aparece al registrar producción ni ventas")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['orden', 'id']

    def __str__(self):
        return self.nombre

# PRODUCCIÓN POR TIPO DE CUBETA (JOHAN)
# Cada registro diario tiene una fila por cada tipo de cubeta que se recogió ese día.
NOMBRE_SIN_CLASIFICAR = 'Sin clasificar'


class ProduccionTipo(models.Model):
    registro = models.ForeignKey(RegistroProduccion, on_delete=models.CASCADE, related_name='detalles')
    tipo = models.ForeignKey(TipoCubeta, on_delete=models.PROTECT, related_name='producciones')
    huevos = models.PositiveIntegerField(help_text="Huevos de este tipo que se recogieron ese día")
    cubetas = models.PositiveIntegerField(default=0, help_text="Cubetas completas (se calcula solo)")
    sobrantes = models.PositiveSmallIntegerField(default=0, help_text="Huevos que quedan sin completar cubeta (se calcula solo)")

    class Meta:
        ordering = ['tipo__orden', 'tipo_id']
        constraints = [
            models.UniqueConstraint(fields=['registro', 'tipo'], name='un_tipo_por_registro'),
        ]

    def __str__(self):
        return f"{self.registro.fecha} - {self.tipo}: {self.huevos} huevos"


def recalcular_tipos(tipos):
    """
    Recalcula las cubetas y los sobrantes de los tipos indicados.
    Los huevos que sobran (menos de 30) pasan al siguiente registro del mismo tipo.
    Después actualiza los totales del registro diario (huevos y cubetas).
    """
    registros_tocados = set()
    for tipo in tipos:
        if tipo.nombre == NOMBRE_SIN_CLASIFICAR:
            continue   # los registros viejos se dejan como estaban
        detalles = list(
            ProduccionTipo.objects.filter(tipo=tipo).order_by('registro__fecha', 'registro_id')
        )
        sobra = 0
        for d in detalles:
            total = d.huevos + sobra
            d.cubetas = total // HUEVOS_POR_CUBETA
            d.sobrantes = total % HUEVOS_POR_CUBETA
            sobra = d.sobrantes
        ProduccionTipo.objects.bulk_update(detalles, ['cubetas', 'sobrantes'])
        registros_tocados.update(d.registro_id for d in detalles)
    actualizar_totales(registros_tocados)


def actualizar_totales(registros_ids):
    """El registro diario guarda la suma de sus tipos (así los reportes siguen funcionando)."""
    if not registros_ids:
        return
    sumas = (ProduccionTipo.objects.filter(registro_id__in=registros_ids)
             .values('registro_id')
             .annotate(h=models.Sum('huevos'), c=models.Sum('cubetas')))
    por_registro = {s['registro_id']: s for s in sumas}
    registros = list(RegistroProduccion.objects.filter(pk__in=registros_ids))
    for r in registros:
        s = por_registro.get(r.pk)
        r.cantidad_huevos = s['h'] if s else 0
        r.cantidad_cubetas = s['c'] if s else 0
    RegistroProduccion.objects.bulk_update(registros, ['cantidad_huevos', 'cantidad_cubetas'])


def sobrantes_antes(tipo, fecha, registro_id=None):
    """Huevos que venían sobrando de este tipo justo antes de la fecha (y del registro) indicados."""
    qs = ProduccionTipo.objects.filter(tipo=tipo)
    if registro_id is None:
        qs = qs.filter(registro__fecha__lte=fecha)
    else:
        qs = qs.filter(Q(registro__fecha__lt=fecha) | Q(registro__fecha=fecha, registro_id__lt=registro_id))
    ultimo = qs.order_by('-registro__fecha', '-registro_id').first()
    return ultimo.sobrantes if ultimo else 0

# REGISTRO DE CONSUMO DE ALIMENTO (JHON)
class RegistroConsumo(models.Model):
    fecha = models.DateField(default=timezone.localdate)
    tipo_alimento = models.CharField(
        max_length=20,
        choices=[
            ('iniciador', 'Iniciador'),
            ('engorde', 'Engorde'),
            ('finalizador', 'Finalizador'),
            ('medicado', 'Medicado'),
        ],
        null=True, blank=True,
    )
    poblacion_gallinas = models.PositiveIntegerField(default=1000)
    bultos_consumidos = models.DecimalField(max_digits=5, decimal_places=2)
    kilos_por_bulto = models.DecimalField(max_digits=5, decimal_places=2, default=40)
    stock_disponible = models.DecimalField(max_digits=6, decimal_places=2, default=50)
    # Gallinas a las que se les dio este alimento. Los registros antiguos quedan vacíos
    # (no se inventa el dato); en ellos el cálculo usa la población de la etapa.
    gallinas_alimentadas = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Número de gallinas a las que se les suministró este alimento",
    )

# Rango estándar diario de gramos por gallina
    CONSUMO_MIN_G_AVE = 80.0
    CONSUMO_MAX_G_AVE = 130.0

    @property
    def consumo_gramos_por_gallina(self):
        """Calcula el consumo diario en gramos por gallina (g/ave/día)"""
        gallinas = self.gallinas_alimentadas or self.poblacion_gallinas
        if gallinas and gallinas > 0 and self.bultos_consumidos:
            total_kilos = float(self.bultos_consumidos) * float(self.kilos_por_bulto)
            total_gramos = total_kilos * 1000
            return round(total_gramos / gallinas, 2)
        return 0.0

    @property
    def es_consumo_anomalo(self):
        """Verifica si el consumo está fuera del rango esperado"""
        g_ave = self.consumo_gramos_por_gallina
        return g_ave < self.CONSUMO_MIN_G_AVE or g_ave > self.CONSUMO_MAX_G_AVE
    @property
    def stock_restante(self):
        return self.stock_disponible - self.bultos_consumidos
    
    def clean(self):
        if self.bultos_consumidos is None or self.bultos_consumidos <= 0:
            raise ValidationError({
                'bultos_consumidos': 'El número de bultos debe ser mayor a cero.'
            })

        if self.tipo_alimento:
            # La población sale de la etapa, solo al crear el registro
            if self._state.adding:
                poblacion = poblacion_etapa(self.tipo_alimento)
                if poblacion <= 0:
                    raise ValidationError({
                        'tipo_alimento':
                            f'No hay gallinas en etapa {self.get_tipo_alimento_display()}. '
                            f'Regístralas primero en Inventario.'
                    })
                self.poblacion_gallinas = poblacion
                if self.gallinas_alimentadas is None or self.gallinas_alimentadas <= 0:
                    raise ValidationError({
                        'gallinas_alimentadas': 'Indica a cuántas gallinas se les dio este alimento.'
                    })
                if self.gallinas_alimentadas > poblacion:
                    raise ValidationError({
                        'gallinas_alimentadas':
                            f'En etapa {self.get_tipo_alimento_display()} solo hay {poblacion} gallinas vivas.'
                    })

            disponible = stock_alimento(self.tipo_alimento, excluir_id=self.pk)
            if self.bultos_consumidos > disponible:
                raise ValidationError({
                    'bultos_consumidos':
                        f'Solo quedan {disponible} bultos de '
                        f'{self.get_tipo_alimento_display()}.'
                })
            self.stock_disponible = disponible
#(JEFFRY)

class Lote(models.Model):
    ETAPAS = [
        ('iniciador', 'Iniciador'),
        ('engorde', 'Engorde'),
        ('finalizador', 'Finalizador'),
        ('medicado', 'Medicado'),
    ]

    nombre = models.CharField(max_length=100)
    etapa = models.CharField(max_length=20, choices=ETAPAS, null=True, blank=True)
    fecha_ingreso = models.DateField()
    cantidad_inicial = models.PositiveIntegerField(help_text="Cantidad de gallinas al iniciar el lote")

    def __str__(self):
        if self.etapa:
            return f"{self.nombre} ({self.get_etapa_display()})"
        return self.nombre

    @classmethod
    def con_muertes(cls):
        """Lotes con sus muertes ya sumadas en la misma consulta (evita una consulta por cada lote)."""
        from django.db.models.functions import Coalesce
        return cls.objects.annotate(muertes_sumadas=Coalesce(models.Sum('mortalidades__cantidad'), 0))

    @property
    def total_muertes(self):
        if getattr(self, 'muertes_sumadas', None) is not None:
            return self.muertes_sumadas
        return self.mortalidades.aggregate(total=models.Sum('cantidad'))['total'] or 0

    @property
    def aves_vivas(self):
        return self.cantidad_inicial - self.total_muertes

# REGISTRO DE MORTALIDAD (JEFFRY)
class RegistroMortalidad(models.Model):
    CAUSAS = [
    ('enfermedad', 'Enfermedad'),
    ('calor', 'Estrés calórico'),
    ('depredador', 'Depredador'),
    ('accidente', 'Accidente'),
    ('desconocida', 'Causa desconocida'),
    ('otra', 'Otra'),
    ]

    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name='mortalidades')
    fecha = models.DateField()
    cantidad = models.PositiveIntegerField()
    causa = models.CharField(max_length=20, choices=CAUSAS, default='desconocida')
    observaciones = models.TextField(blank=True)
    registrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.lote} - {self.fecha} ({self.cantidad})"


# VENTA DE HUEVOS Y CUBETAS (ANDRÉS)
class Venta(models.Model):
    fecha = models.DateField(default=timezone.localdate)
    cliente = models.ForeignKey('Cliente', on_delete=models.PROTECT, related_name='ventas')
    tipo = models.ForeignKey('TipoCubeta', on_delete=models.PROTECT, related_name='ventas')
    cantidad_huevos = models.PositiveIntegerField()
    cantidad_cubetas = models.PositiveIntegerField()
    clasificacion = models.CharField(
        max_length=5, choices=ClasificacionHuevo.choices, blank=True, default='',
    )
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, help_text="Precio por cubeta")
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    registrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.fecha} - {self.cliente} - ${self.total}"

    def save(self, *args, **kwargs):
        # Calcular el total automáticamente antes de guardar
        self.total = self.cantidad_cubetas * self.precio_unitario
        super().save(*args, **kwargs)


# INVENTARIO DE ALIMENTO (ANDRÉS)

class Alimento(models.Model):
    TIPOS = [
        ('iniciador', 'Iniciador'),
        ('engorde', 'Engorde'),
        ('finalizador', 'Finalizador'),
        ('medicado', 'Medicado'),
    ]

    fecha = models.DateField(default=timezone.localdate, editable=False)
    tipo = models.CharField(max_length=20, choices=TIPOS)
    cantidad_bultos = models.PositiveIntegerField()
    kilos_por_bulto = models.DecimalField(max_digits=5, decimal_places=2, default=40.0)
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    costo_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    proveedor = models.CharField(max_length=150)
    registrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.fecha} - {self.get_tipo_display()} - {self.cantidad_bultos} bultos"

    def save(self, *args, **kwargs):
        # Calcular costo total automáticamente
        self.costo_total = self.cantidad_bultos * self.costo_unitario
        super().save(*args, **kwargs)



# INVENTARIO Y ALERTAS DE STOCK (JHON)
class Inventario(models.Model):
    TIPOS_INSUMO = [('alimento', 'Alimento'), ('vacuna', 'Vacuna')]
    
    tipo = models.CharField(max_length=20, choices=TIPOS_INSUMO)
    stock_actual = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    stock_minimo = models.PositiveIntegerField(default=0)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Inventario'
        verbose_name_plural = 'Inventarios'

    def __str__(self):
        return f"{self.get_tipo_display()} - Stock: {self.stock_actual}"

    @property
    def stock_bajo(self):
        return self.stock_actual <= self.stock_minimo

    def verificar_alerta(self):
        if self.stock_bajo:
            AlertaStock.objects.get_or_create(
                inventario=self, activa=True,
                defaults={'mensaje': f'Stock bajo de {self.get_tipo_display()}. Actual: {self.stock_actual}, Mínimo: {self.stock_minimo}.'}
            )
        else:
            self.alertas.filter(activa=True).update(activa=False, resuelta_en=timezone.now())

class AlertaStock(models.Model):
    inventario = models.ForeignKey(Inventario, on_delete=models.CASCADE, related_name='alertas')
    mensaje = models.CharField(max_length=255)
    activa = models.BooleanField(default=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    resuelta_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-creada_en']
        verbose_name = 'Alerta de stock'
        verbose_name_plural = 'Alertas de stock'

    def __str__(self):
        estado = 'Activa' if self.activa else 'Resuelta'
        return f"{self.inventario.get_tipo_display()} - {estado}"


class GastoOperativo(models.Model):
    CATEGORIAS = (
        ('servicios', 'Servicios públicos'),
        ('transporte', 'Transporte'),
        ('empaque', 'Empaque'),
        ('mano_obra', 'Mano de obra'),
        ('insumos', 'Insumos'),
        ('otro', 'Otro'),
    )

    categoria = models.CharField(max_length=100, choices=CATEGORIAS)
    descripcion = models.CharField(max_length=200)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    fecha = models.DateField(default=timezone.localdate, editable=False)
    registrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Gasto Operativo'
        verbose_name_plural = 'Gastos Operativos'
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.get_categoria_display()} - ${self.monto}"

    # JOHAN CLIENTESS
# JOHAN CLIENTES
class Cliente(models.Model):
    nombre = models.CharField(max_length=100, unique=True)
    telefono = models.CharField(max_length=20, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    # Resúmenes del cliente: se calculan con sus ventas y sus abonos
    @property
    def cubetas_compradas(self):
        return self.ventas.aggregate(total=models.Sum('cantidad_cubetas'))['total'] or 0

    @property
    def total_comprado(self):
        return self.ventas.aggregate(total=models.Sum('total'))['total'] or 0

    @property
    def total_pagado(self):
        return self.abonos.aggregate(total=models.Sum('monto'))['total'] or 0

    @property
    def deuda(self):
        return self.total_comprado - self.total_pagado


# PAGOS (ABONOS) DE LOS CLIENTES
class Abono(models.Model):
    cliente = models.ForeignKey('Cliente', on_delete=models.PROTECT, related_name='abonos')
    fecha = models.DateField(default=timezone.localdate)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    nota = models.CharField(max_length=200, blank=True)
    registrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"{self.fecha} - {self.cliente} - ${self.monto}"

# SEGUIMIENTO DE VACUNACIÓN (JEFFRY - HU-005)
class RegistroVacunacion(models.Model):
    VACUNAS = [
        ('newcastle', 'Newcastle'),
        ('bronquitis', 'Bronquitis Infecciosa'),
        ('gumboro', 'Gumboro'),
        ('viruela', 'Viruela Aviar'),
        ('otra', 'Otra'),
    ]

    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name='vacunaciones')
    fecha_aplicacion = models.DateField()
    vacuna = models.CharField(max_length=30, choices=VACUNAS)
    gallinas_vacunadas = models.PositiveIntegerField()
    requiere_refuerzo = models.BooleanField(default=False, help_text="¿Esta vacuna necesita una segunda dosis?")
    dias_para_refuerzo = models.PositiveIntegerField(default=0, help_text="Días de espera para el refuerzo")
    registrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha_aplicacion']

    def __str__(self):
        return f"{self.get_vacuna_display()} - {self.lote} ({self.fecha_aplicacion})"

    @property
    def fecha_proximo_refuerzo(self):
        """Calcula la fecha del próximo refuerzo automáticamente"""
        if self.requiere_refuerzo and self.dias_para_refuerzo > 0:
            from datetime import timedelta
            return self.fecha_aplicacion + timedelta(days=self.dias_para_refuerzo)
        return None

def stock_alimento(tipo, excluir_id=None):
    """Bultos disponibles de un tipo: ingresados - consumidos."""
    ingresado = Alimento.objects.filter(tipo=tipo).aggregate(
        t=Sum('cantidad_bultos'))['t'] or 0

    consumos = RegistroConsumo.objects.filter(tipo_alimento=tipo)
    if excluir_id:
        consumos = consumos.exclude(pk=excluir_id)
    consumido = consumos.aggregate(t=Sum('bultos_consumidos'))['t'] or Decimal('0')

    return Decimal(ingresado) - consumido


def sincronizar_inventario_alimento():
    """Pone en Inventario(alimento) el stock real y revisa las alertas."""
    total = sum(stock_alimento(codigo) for codigo, _ in Alimento.TIPOS)
    inv, _ = Inventario.objects.get_or_create(tipo='alimento')
    inv.stock_actual = max(total, Decimal('0'))
    inv.save()
    inv.verificar_alerta()


@receiver([post_save, post_delete], sender=Alimento)
@receiver([post_save, post_delete], sender=RegistroConsumo)
def actualizar_inventario(sender, **kwargs):
    sincronizar_inventario_alimento()

def poblacion_etapa(etapa):
    """Gallinas vivas en una etapa: suma de aves vivas de sus lotes."""
    return sum(max(l.aves_vivas, 0) for l in Lote.con_muertes().filter(etapa=etapa))