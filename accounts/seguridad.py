"""Límite de intentos de inicio de sesión (sin dependencias externas: usa la caché de Django).

- 5 intentos fallidos con el mismo usuario desde la misma IP  -> bloqueo de 15 minutos.
- 20 intentos fallidos desde la misma IP (con cualquier usuario) -> bloqueo de 15 minutos.
Un inicio de sesión correcto borra el contador de ese usuario.

Nota: la caché por defecto vive en la memoria del proceso; con un solo proceso (runserver o un servidor
pequeño) es suficiente. Con varios procesos, configurar CACHES con una caché compartida (ver PROPUESTA_SEGURIDAD.md).
"""
import math
import time

from django.core.cache import cache

MAX_POR_USUARIO = 5
MAX_POR_IP = 20
BLOQUEO_SEGUNDOS = 15 * 60


def _ip(request):
    # Solo REMOTE_ADDR: X-Forwarded-For lo puede inventar cualquiera.
    return request.META.get('REMOTE_ADDR', '') or 'sin-ip'


def _claves(request, username):
    ip = _ip(request)
    return f'login-fallos:{ip}:{(username or "").strip().lower()[:150]}', f'login-fallos-ip:{ip}'


def minutos_de_bloqueo(request, username):
    """Minutos que faltan si está bloqueado; 0 si puede intentar."""
    ahora = time.time()
    restante = 0
    for clave, maximo in zip(_claves(request, username), (MAX_POR_USUARIO, MAX_POR_IP)):
        dato = cache.get(clave)
        if dato and dato['fallos'] >= maximo:
            restante = max(restante, dato['hasta'] - ahora)
    return math.ceil(restante / 60) if restante > 0 else 0


def registrar_fallo(request, username):
    hasta = time.time() + BLOQUEO_SEGUNDOS
    for clave in _claves(request, username):
        dato = cache.get(clave) or {'fallos': 0}
        dato = {'fallos': dato['fallos'] + 1, 'hasta': hasta}
        cache.set(clave, dato, BLOQUEO_SEGUNDOS)


def limpiar_fallos(request, username):
    cache.delete(_claves(request, username)[0])


# --- Recuperación de contraseña: evita que alguien llene de correos una cuenta (o gaste el cupo de Gmail) ---
MAX_RECUPERACION_POR_CORREO = 3     # por hora
MAX_RECUPERACION_POR_IP = 10        # por hora
VENTANA_RECUPERACION = 60 * 60


def _contar(clave, segundos):
    """Suma 1 al contador de la clave (que vence en `segundos`) y devuelve el valor nuevo."""
    if cache.add(clave, 1, segundos):
        return 1
    try:
        return cache.incr(clave)
    except ValueError:   # venció justo entre add e incr
        cache.set(clave, 1, segundos)
        return 1


def recuperacion_permitida(request, email):
    """True si se puede enviar otro correo de recuperación a ese correo desde esa IP."""
    correo = (email or '').strip().lower()[:254]
    por_correo = _contar(f'recuperar-correo:{correo}', VENTANA_RECUPERACION)
    por_ip = _contar(f'recuperar-ip:{_ip(request)}', VENTANA_RECUPERACION)
    return por_correo <= MAX_RECUPERACION_POR_CORREO and por_ip <= MAX_RECUPERACION_POR_IP
