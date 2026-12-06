"""Permisos del galpón.

Administrador = usuario con is_superuser. Los demás usuarios registran, consultan y editan,
pero solo el administrador elimina registros. La regla se aplica en el servidor (la vista),
no solo ocultando botones: un POST directo de un usuario normal también se rechaza.
"""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

MENSAJE_SOLO_ADMIN = 'Solo un administrador puede eliminar registros.'


def es_administrador(user):
    return user.is_authenticated and user.is_superuser


def solo_administrador(destino):
    """Exige sesión iniciada y ser administrador. Si no lo es, vuelve a `destino` con un aviso."""
    def decorador(vista):
        @login_required
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not es_administrador(request.user):
                messages.error(request, MENSAJE_SOLO_ADMIN)
                return redirect(destino)
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador
