from .models import Lote
import re

from django import forms
from django.utils import timezone
from .models import (
    CAMPOS_CLASIFICACION, HUEVOS_POR_CUBETA, Alimento, ClasificacionHuevo, GastoOperativo, Inventario,
    RegistroConsumo, RegistroMortalidad, RegistroProduccion, RegistroVacunacion, TipoCubeta, Venta,
)


class FechaRegistroForm(forms.ModelForm):
    fecha = forms.DateField(widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['fecha'].widget.attrs['max'] = timezone.localdate().isoformat()

    def clean_fecha(self):
        fecha = self.cleaned_data['fecha']
        if fecha > timezone.localdate():
            raise forms.ValidationError('La fecha no puede ser futura.')
        return fecha


class RegistroProduccionForm(FechaRegistroForm):
    cantidad_huevos = forms.IntegerField(min_value=1, label='Cantidad de huevos recolectados')
    cantidad_huevos_rotos = forms.IntegerField(min_value=0, required=False, label='Cantidad de huevos rotos')
    cantidad_cubetas = forms.IntegerField(min_value=0, label='Número de cubetas armadas')
    unidad_clasificacion = forms.ChoiceField(
        label='Unidad de la clasificación', required=False,
        choices=[('cubetas', 'Cubetas de 30 huevos'), ('huevos', 'Huevos individuales')],
        initial='cubetas',
    )

    class Meta:
        model = RegistroProduccion
        fields = (
            'fecha', 'cantidad_huevos', 'cantidad_huevos_rotos', 'cantidad_cubetas',
            'unidad_clasificacion', *CAMPOS_CLASIFICACION.values(),
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and not self.is_bound:
            campos = CAMPOS_CLASIFICACION.values()
            if any(self.initial[campo] % HUEVOS_POR_CUBETA for campo in campos):
                self.initial['unidad_clasificacion'] = 'huevos'
            else:
                for campo in campos:
                    self.initial[campo] //= HUEVOS_POR_CUBETA

    def clean(self):
        datos = super().clean()
        campos = ('cantidad_huevos_rotos', *CAMPOS_CLASIFICACION.values())
        for campo in campos:
            if campo in datos and datos[campo] is None:
                datos[campo] = 0

        total = datos.get('cantidad_huevos')
        rotos = datos.get('cantidad_huevos_rotos')
        if datos.get('unidad_clasificacion') == 'cubetas':
            campos = CAMPOS_CLASIFICACION.values()
            cubetas = datos.get('cantidad_cubetas')
            if cubetas is not None and sum(datos.get(campo, 0) for campo in campos) > cubetas:
                self.add_error('unidad_clasificacion', 'Las cubetas clasificadas no pueden superar las cubetas armadas.')
            for campo in campos:
                if campo in datos:
                    datos[campo] *= HUEVOS_POR_CUBETA
        if total is not None and rotos is not None:
            if rotos > total:
                self.add_error('cantidad_huevos_rotos', 'Los huevos rotos no pueden superar el total recolectado.')
            elif sum(datos.get(campo, 0) for campo in CAMPOS_CLASIFICACION.values()) > total - rotos:
                self.add_error(None, 'Los huevos clasificados no pueden superar los huevos recolectados menos los rotos.')
        return datos



class RegistroConsumoForm(forms.ModelForm):
    class Meta:
        model = RegistroConsumo
        fields = ['tipo_alimento', 'bultos_consumidos', 'gallinas_alimentadas']
        widgets = {
            'tipo_alimento': forms.Select(attrs={'class': 'form-control'}),
            'gallinas_alimentadas': forms.NumberInput(attrs={'class': 'form-control', 'min': '1', 'step': '1'}),
            'bultos_consumidos': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01'
            }),
        }
        labels = {
            'tipo_alimento': 'Tipo de alimento',
            'bultos_consumidos': 'Bultos de alimento gastados hoy',
            'gallinas_alimentadas': 'Gallinas alimentadas',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_alimento'].required = True
        self.fields['gallinas_alimentadas'].required = True
        self.fields['gallinas_alimentadas'].error_messages['required'] = (
            'Indica a cuántas gallinas se les dio este alimento.')
class CantidadInicialLoteForm(forms.ModelForm):
    class Meta:
        model = Lote
        fields = ['cantidad_inicial']
        labels = {'cantidad_inicial': 'Cantidad inicial de gallinas'}

    def clean_cantidad_inicial(self):
        cantidad = self.cleaned_data['cantidad_inicial']
        muertes = self.instance.total_muertes
        if cantidad < max(1, muertes):
            raise forms.ValidationError(
                f'Ingresa al menos {max(1, muertes)} gallinas. '
                f'El lote tiene {muertes} bajas registradas.'
            )
        return cantidad

class FormularioConLote(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and 'lote' not in self.initial:
            lotes = list(self.fields['lote'].queryset.values_list('pk', flat=True)[:2])
            if len(lotes) == 1:
                self.initial['lote'] = lotes[0]


class RegistroMortalidadForm(FormularioConLote):
    class Meta:
        model = RegistroMortalidad
        fields = ['lote', 'fecha', 'cantidad', 'causa', 'observaciones']
        widgets = {
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'observaciones': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Opcional'}),
        }
        labels = {
            'lote': 'Lote',
            'fecha': 'Fecha',
            'cantidad': 'Cantidad de aves muertas',
            'causa': 'Causa',
            'observaciones': 'Observaciones',
        }
        help_texts = {
            'cantidad': 'Número entero, mayor a cero, y no mayor al total de aves vivas del lote.',
        }

    # ✅ CRITERIO 4 (versión original de Jeffry). La fusión del commit 5259ab8 la dejó dentro de un
    # "clean_cliente" (este formulario no tiene cliente) después de un return, y nunca se ejecutaba.
    def clean_cantidad(self):
        cantidad = self.cleaned_data.get('cantidad')
        lote = self.cleaned_data.get('lote')

        if cantidad is None or cantidad <= 0:
            raise forms.ValidationError(
                "La cantidad debe ser mayor a cero."
            )

        if lote:
            disponibles = lote.aves_vivas

            # Al editar, devolver temporalmente al cálculo
            # las muertes del registro actual.
            if self.instance.pk and self.instance.lote_id == lote.pk:
                disponibles += self.instance.cantidad

            if cantidad > disponibles:
                raise forms.ValidationError(
                    f"No puedes registrar más de "
                    f"{max(0, disponibles)} muertes en este lote."
                )

        return cantidad

    def clean_fecha(self):
        fecha = self.cleaned_data.get('fecha')
        lote = self.cleaned_data.get('lote')

        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError(
                "No se puede registrar una fecha futura."
            )

        if fecha and lote and fecha < lote.fecha_ingreso:
            raise forms.ValidationError(
                "La fecha no puede ser anterior al ingreso del lote."
            )

        return fecha



class PrecioCubetaField(forms.DecimalField):
    def to_python(self, value):
        if isinstance(value, str):
            value = value.strip()
            if re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{1,2})?', value):
                value = value.replace('.', '')
            if re.fullmatch(r'[0-9]+,[0-9]{1,2}', value):
                value = value.replace(',', '.')
        return super().to_python(value)


class VentaForm(FechaRegistroForm):
    # INTEGRACIÓN: la clasificación (A, AA, AAA, Jumbo) se elige con el tipo de cubeta,
    # que trae el precio de la página de precios. El campo "clasificacion" de la venta
    # se llena solo a partir del tipo (ver clasificacion_de_tipo), así nunca se contradicen.

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo'].empty_label = 'Elige el tipo...'
        self.fields['tipo'].error_messages['required'] = 'Debes elegir la clasificación (tipo de cubeta).'
        self.fields['tipo'].error_messages['invalid_choice'] = 'El tipo de cubeta elegido no es válido.'

    def clean_tipo(self):
        tipo = self.cleaned_data.get('tipo')
        # Las ventas nuevas deben llevar una clasificación vigente (A, AA, AAA o Jumbo).
        # Al editar una venta antigua se permite conservar su tipo original.
        es_su_tipo_original = self.instance.pk and tipo and tipo.pk == self.instance.tipo_id
        if tipo and not tipo.activo and not es_su_tipo_original:
            vigentes = ', '.join(TipoCubeta.objects.filter(activo=True).values_list('nombre', flat=True))
            raise forms.ValidationError(f'Elige una clasificación vigente: {vigentes}.')
        return tipo

    class Meta:
        model = Venta
        fields = ['fecha', 'cliente', 'tipo', 'cantidad_cubetas', 'precio_unitario']
        widgets = {
            'cantidad_cubetas': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'precio_unitario': forms.TextInput(attrs={'class': 'form-control', 'inputmode': 'decimal'}),
        }
        field_classes = {'precio_unitario': PrecioCubetaField}
        labels = {
            'cliente': 'Cliente',
            'tipo': 'Clasificación (tipo de cubeta)',
            'cantidad_cubetas': 'Cantidad de cubetas',
            'precio_unitario': 'Precio por cubeta',
        }

    def clean_cliente(self):
        cliente = self.cleaned_data.get('cliente')

        if not cliente:
            raise forms.ValidationError('El nombre del cliente es obligatorio.')

        return cliente

    def clean_cantidad_cubetas(self):
        cantidad = self.cleaned_data.get('cantidad_cubetas')
        if cantidad is None or cantidad <= 0:
            raise forms.ValidationError('La cantidad de cubetas debe ser mayor a cero.')
        return cantidad

    def clean_precio_unitario(self):
        precio = self.cleaned_data.get('precio_unitario')
        if precio is None or precio <= 0:
            raise forms.ValidationError('El precio debe ser mayor a cero.')
        if precio != precio.to_integral_value():
            raise forms.ValidationError('Ingresa el precio en pesos colombianos enteros.')
        return precio


class AlimentoForm(forms.ModelForm):
    class Meta:
        model = Alimento
        fields = ['tipo', 'cantidad_bultos', 'kilos_por_bulto', 'costo_unitario', 'proveedor']
        widgets = {
            'tipo': forms.Select(attrs={'class': 'form-control'}),
            'cantidad_bultos': forms.NumberInput(attrs={'class': 'form-control'}),
            'kilos_por_bulto': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'costo_unitario': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'proveedor': forms.TextInput(attrs={'class': 'form-control'}),
        }
        labels = {
            'tipo': 'Tipo de alimento',
            'cantidad_bultos': 'Cantidad de bultos',
            'kilos_por_bulto': 'Kilos por bulto',
            'costo_unitario': 'Costo unitario por bulto',
            'proveedor': 'Proveedor',
        }

class InventarioForm(forms.ModelForm):

    stock_actual = forms.IntegerField(
        min_value=0,
        required=True,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '1',
            'min': '0',
            'placeholder': 'Ingrese una cantidad'
        })
    )

    stock_minimo = forms.IntegerField(
        min_value=0,
        required=True,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '1',
            'min': '0',
            'placeholder': 'Ingrese una cantidad'
        })
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if not self.is_bound and not self.instance.pk:
            self.fields['stock_actual'].initial = None
            self.fields['stock_minimo'].initial = None

    class Meta:
        model = Inventario
        fields = ['tipo', 'stock_actual', 'stock_minimo']

        widgets = {
            'tipo': forms.Select(attrs={
                'class': 'form-control'
            }),
        }

        labels = {
            'tipo': 'Tipo de insumo',
            'stock_actual': 'Stock actual',
            'stock_minimo': 'Límite mínimo',
        }



class AgregarBultosForm(forms.Form):
    tipo = forms.ChoiceField(
        choices=Inventario.TIPOS_INSUMO,
        label='Tipo de insumo',
        widget=forms.Select(attrs={'class': 'form-control'})
    )

    cantidad = forms.DecimalField(
        label='Cantidad de bultos que ingresan',
        min_value=0.01,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0.01',
            'placeholder': 'Ej. 10'
        })
    )



class GastoOperativoForm(forms.ModelForm):
    class Meta:
        model = GastoOperativo
        fields = ['categoria', 'descripcion', 'monto']
        widgets = {
            'categoria': forms.Select(attrs={'class': 'form-control'}),
            'descripcion': forms.TextInput(attrs={'class': 'form-control'}),
            'monto': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
        }
        labels = {
            'categoria': 'Categoría',
            'descripcion': 'Descripción',
            'monto': 'Monto',
        }



# ... (tus otros forms) ...

class RegistroVacunacionForm(FormularioConLote):
    class Meta:
        model = RegistroVacunacion
        fields = ['lote', 'fecha_aplicacion', 'vacuna', 'gallinas_vacunadas', 'requiere_refuerzo', 'dias_para_refuerzo']
        widgets = {
            'fecha_aplicacion': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }

    # ✅ CRITERIO 4: Validar fecha futura y cantidad
    def clean_fecha_aplicacion(self):
        fecha = self.cleaned_data.get('fecha_aplicacion')
        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError("No se puede registrar una fecha futura.")
        return fecha

    def clean_gallinas_vacunadas(self):
        cantidad = self.cleaned_data.get('gallinas_vacunadas')
        lote = self.cleaned_data.get('lote')
        
        if cantidad is None or cantidad <= 0:
            raise forms.ValidationError("La cantidad debe ser mayor a cero.")
        
        if lote and cantidad > lote.aves_vivas:
            raise forms.ValidationError(f"No puedes vacunar más gallinas de las que hay vivas en el lote ({lote.aves_vivas}).")
        
        return cantidad

    # ✅ CRITERIO 3: Advertencia de cobertura parcial
    def clean(self):
        cleaned_data = super().clean()
        lote = cleaned_data.get('lote')
        cantidad = cleaned_data.get('gallinas_vacunadas')

        if lote and cantidad and cantidad < lote.aves_vivas:
            # Lanzamos una advertencia, no un error bloqueante
            self.add_warning = f"Atención: Solo se vacunaron {cantidad} de {lote.aves_vivas} gallinas vivas. Cobertura parcial."
        
        return cleaned_data
