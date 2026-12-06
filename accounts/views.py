from django.contrib.auth.models import User
from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from .forms import RegistroForm
import logging

from django.http import HttpResponseRedirect

from .seguridad import limpiar_fallos, minutos_de_bloqueo, recuperacion_permitida, registrar_fallo

logger = logging.getLogger(__name__)


def _cuenta_pendiente(username, password):
    """True si existe la cuenta, está esperando aprobación y la contraseña es la correcta."""
    user = User.objects.filter(username=username, is_active=False).first()
    return user is not None and user.check_password(password)
from django.contrib import messages
from django.contrib.auth.views import (PasswordResetView, PasswordResetDoneView, PasswordResetConfirmView, PasswordResetCompleteView,)

def login_view(request):
    if request.user.is_authenticated:
        return redirect('accounts:home')

    error = None

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''

        espera = minutos_de_bloqueo(request, username)
        if espera:
            error = (f"Demasiados intentos fallidos. Espera {espera} minuto{'s' if espera != 1 else ''} "
                     "o recupera tu contraseña.")
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None:
                limpiar_fallos(request, username)
                login(request, user)
                return redirect('accounts:home')
            if _cuenta_pendiente(username, password):
                error = "Tu cuenta aún no ha sido aprobada por un administrador."
            else:
                registrar_fallo(request, username)
                error = "Usuario o contraseña incorrectos."

    return render(request, 'login.html', {'error': error})

def registro_view(request):
    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            form.save()   # la cuenta queda inactiva hasta que un administrador la apruebe
            messages.success(request, 'Cuenta creada. Un administrador debe aprobarla antes de que '
                                      'puedas iniciar sesión.')
            return redirect('accounts:login')
    else:
        form = RegistroForm()

    return render(request, 'registro.html', {'form': form})

@require_http_methods(['GET', 'POST'])
def cierre(request):
    # Solo se cierra la sesión con POST (botón con token CSRF): un enlace de otra página no puede cerrarla.
    if request.method == 'POST':
        logout(request)
        return redirect('accounts:login')
    return redirect('accounts:home' if request.user.is_authenticated else 'accounts:login')

@login_required
def home_view(request):
    pendientes = 0
    if request.user.is_superuser:
        pendientes = User.objects.filter(is_active=False, last_login__isnull=True).count()
    return render(request, 'home.html', {'cuentas_pendientes': pendientes})

class password_reset_view(PasswordResetView):
    template_name = 'recuperar.html'
    email_template_name = 'recuperar_correo.html'
    subject_template_name = 'recuperar_asunto.txt'   # el de Django decía "Contraseña restablecida"
    # Si Gmail falla, Django registra el error (logger "django.contrib.auth", visible en la terminal)
    # y muestra igual la pantalla de "enviado": así no se revela si el correo existe.
    success_url = '/recuperar/enviado/'

    def form_valid(self, form):
        # Solicitudes repetidas: se muestra la misma pantalla de "enviado" (no revela nada), pero no se
        # manda otro correo. Límite: 3 por correo y 10 por IP cada hora (ver seguridad.py).
        if not recuperacion_permitida(self.request, form.cleaned_data.get('email')):
            logger.warning('Recuperación de contraseña: demasiadas solicitudes desde %s', self.request.META.get('REMOTE_ADDR'))
            return HttpResponseRedirect(self.get_success_url())
        return super().form_valid(form)

class password_reset_done_view(PasswordResetDoneView):
    template_name = 'recuperar_enviado.html'

class password_reset_confirm_view(PasswordResetConfirmView):
    template_name = 'recuperar_confirmar.html'
    success_url = '/recuperar/completado/'

class password_reset_complete_view(PasswordResetCompleteView):
    template_name = 'recuperar_completado.html'

