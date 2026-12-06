from django import forms
from django.utils import timezone
from .models import RegistroConsumo
from .models import RegistroMortalidad
from .models import Venta, Alimento, Inventario, GastoOperativo
from .models import RegistroVacunacion



class RegistroConsumoForm(forms.ModelForm):
    class Meta:
        model = RegistroConsumo
        fields = ['tipo_alimento', 'bultos_consumidos']
        widgets = {
            'tipo_alimento': forms.Select(attrs={'class': 'form-control'}),
            'bultos_consumidos': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01'
            }),
        }
        labels = {
            'tipo_alimento': 'Tipo de alimento',
            'bultos_consumidos': 'Bultos de alimento gastados hoy',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_alimento'].required = True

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

    # ✅ CRITERIO 3
    def clean_cliente(self):
        cliente = self.cleaned_data.get('cliente')
        if not cliente or not cliente.strip():
            raise forms.ValidationError('El nombre del cliente es obligatorio.')
        return cliente.strip()

        # ✅ CRITERIO 4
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



class VentaForm(forms.ModelForm):
    class Meta:
        model = Venta
        fields = ['cliente', 'cantidad_cubetas', 'precio_unitario']
        widgets = {
            'cantidad_cubetas': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'precio_unitario': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0.01'}),
        }
        labels = {
            'cliente': 'Cliente',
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
