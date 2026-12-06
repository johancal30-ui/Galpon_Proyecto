"""Cierre de sesión por inactividad sin escribir en la base de datos en cada clic.

Antes: SESSION_SAVE_EVERY_REQUEST = True -> una escritura en SQLite por cada página (~0,1-0,3 s en este PC).
Ahora: la sesión se renueva como máximo cada RENOVAR_CADA segundos mientras el usuario está activo.
La sesión sigue venciendo a los SESSION_COOKIE_AGE segundos (15 min) desde la última renovación, es decir,
entre 14,5 y 15 minutos después del último clic.
"""
import time

RENOVAR_CADA = 30  # segundos


class RenovarSesionPorActividad:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated:
            ahora = int(time.time())
            if ahora - request.session.get('_actividad', 0) >= RENOVAR_CADA:
                request.session['_actividad'] = ahora   # marca la sesión como modificada -> se guarda y renueva
        return self.get_response(request)
