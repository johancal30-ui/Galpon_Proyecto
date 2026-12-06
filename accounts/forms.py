from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User


class RegistroForm(UserCreationForm):
    """Registro con correo: lo usa la recuperación de contraseña."""

    email = forms.EmailField(
        label='Correo electrónico',
        max_length=254,
        help_text='Lo usarás para recuperar tu contraseña.',
        widget=forms.EmailInput(attrs={'autocomplete': 'email', 'placeholder': 'tucorreo@ejemplo.com'}),
        error_messages={
            'required': 'El correo electrónico es obligatorio.',
            'invalid': 'Escribe un correo electrónico válido.',
        },
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email')

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data['email'].strip())
        # Un correo solo puede pertenecer a una cuenta, para que la recuperación
        # de contraseña nunca llegue a una cuenta equivocada.
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Ya existe una cuenta con ese correo electrónico.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.is_active = False   # espera la aprobación de un administrador
        if commit:
            user.save()
        return user
