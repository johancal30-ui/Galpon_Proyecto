from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.contrib.auth.models import User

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



# REGISTRO DE CONSUMO DE ALIMENTO (JHON)
class RegistroConsumo(models.Model):
    fecha = models.DateField(default=timezone.now)
    poblacion_gallinas = models.PositiveIntegerField()
    bultos_consumidos = models.DecimalField(max_digits=5, decimal_places=2)
    kilos_por_bulto = models.DecimalField(max_digits=5, decimal_places=2, default=40)
    stock_disponible = models.DecimalField(max_digits=6, decimal_places=2, default=50)

# Rango estándar diario de gramos por gallina
    CONSUMO_MIN_G_AVE = 80.0
    CONSUMO_MAX_G_AVE = 130.0

    @property
    def consumo_gramos_por_gallina(self):
        """Calcula el consumo diario en gramos por gallina (g/ave/día)"""
        if self.poblacion_gallinas > 0 and self.bultos_consumidos:
            total_kilos = float(self.bultos_consumidos) * float(self.kilos_por_bulto)
            total_gramos = total_kilos * 1000
            return round(total_gramos / self.poblacion_gallinas, 2)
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
        if (
            self.bultos_consumidos is None
          or self.bultos_consumidos <= 0
    ):
          raise ValidationError({
            'bultos_consumidos':
                'El número de bultos debe ser mayor a cero.'
        })
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

#(JEFFRY)

class Lote(models.Model):
    nombre = models.CharField(max_length=100)
    fecha_ingreso = models.DateField()
    cantidad_inicial = models.PositiveIntegerField(help_text="Cantidad de gallinas al iniciar el lote")

    def __str__(self):
        return self.nombre

    @classmethod
    def totales_poblacion(cls):
        lotes = cls.objects.annotate(bajas=models.Sum('mortalidades__cantidad'))
        inicial = actual = 0
        for cantidad, bajas in lotes.values_list('cantidad_inicial', 'bajas'):
            inicial += cantidad
            actual += cantidad - (bajas or 0)
        return inicial, actual

    @property
    def total_muertes(self):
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

    fecha = models.DateField(auto_now_add=True)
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
    stock_actual = models.PositiveIntegerField(default=0)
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
    fecha = models.DateField(auto_now_add=True)
    registrado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Gasto Operativo'
        verbose_name_plural = 'Gastos Operativos'
        ordering = ['-fecha']

    def __str__(self):
        return f"{self.get_categoria_display()} - ${self.monto}"

    # JOHAN CLIENTESS
class Cliente(models.Model):
        nombre = models.CharField(max_length=100, unique=True)
        telefono = models.CharField(max_length=20, blank=True)
        creado_en = models.DateTimeField(auto_now_add=True)
 
        class Meta:
            ordering = ['nombre']
 
        def __str__(self):
            return self.nombre
# ... (tus otros modelos) ...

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
