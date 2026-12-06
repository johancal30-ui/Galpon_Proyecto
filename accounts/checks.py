"""Comprobaciones de seguridad propias (se ven con "python manage.py check" y "check --deploy").

- accounts.W001: la SECRET_KEY es la que quedó publicada en el historial de Git, o es insegura.
- accounts.W002 (solo con --deploy): producción (DEBUG=False) con la caché en memoria: el límite de intentos de inicio de
  sesión y de recuperación de contraseña no se comparte entre varios procesos del servidor.
- accounts.W003: el correo está configurado para enviarse por SMTP (Gmail) pero falta el usuario o la contraseña.
- accounts.W004 (solo con --deploy): producción con el correo en la consola: los correos de recuperación no se envían.
Nunca se muestra ni se guarda la clave: solo se compara su huella SHA-256.
"""
import hashlib

from django.conf import settings
from django.core.checks import Tags, Warning, register

# Huella SHA-256 de la SECRET_KEY que estuvo escrita en core/settings.py (commits 885014f -> 3bb30cc).
# La huella no permite recuperar la clave; sirve solo para detectar que alguien la sigue usando.
HUELLAS_PUBLICADAS = {
    'ec3543df0588da3f9b62b6bab4b4db9198ba92b40b256cdc8f93771791a4d633',
}


@register(Tags.security)
def revisar_configuracion(app_configs, **kwargs):
    avisos = []
    clave = settings.SECRET_KEY or ''
    if (hashlib.sha256(clave.encode()).hexdigest() in HUELLAS_PUBLICADAS
            or clave.startswith('django-insecure') or len(clave) < 40):
        avisos.append(Warning(
            'La SECRET_KEY es insegura o es la que quedó publicada en el historial de Git.',
            hint='Genera una nueva (ver MANUAL_DE_INSTALACION.md, sección "SECRET_KEY") y ponla solo en el .env.',
            id='accounts.W001',
        ))
    return avisos


@register(Tags.security, deploy=True)   # solo con "check --deploy": es un aviso para el servidor de producción
def revisar_cache(app_configs, **kwargs):
    avisos = []
    cache = settings.CACHES.get('default', {}).get('BACKEND', '')
    if not settings.DEBUG and cache.endswith('LocMemCache'):
        avisos.append(Warning(
            'La caché está en la memoria de cada proceso: con varios procesos el límite de intentos '
            'de inicio de sesión no se comparte.',
            hint='Con varios procesos, pon CACHE_COMPARTIDA=base_de_datos (o archivo) en el .env y ejecuta '
                 '"python manage.py createcachetable". Ver PROPUESTA_SEGURIDAD.md.',
            id='accounts.W002',
        ))
    return avisos


@register(Tags.security)
def revisar_correo(app_configs, **kwargs):
    avisos = []
    smtp = settings.EMAIL_BACKEND.endswith('smtp.EmailBackend')
    if smtp and not (settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD):
        avisos.append(Warning(
            'El correo se enviará por SMTP, pero falta EMAIL_HOST_USER o EMAIL_HOST_PASSWORD en el .env.',
            hint='Ver MANUAL_DE_INSTALACION.md, sección "Correo": cuenta de Gmail y contraseña de aplicación.',
            id='accounts.W003',
        ))
    return avisos


@register(Tags.security, deploy=True)
def revisar_correo_produccion(app_configs, **kwargs):
    avisos = []
    if not settings.DEBUG and settings.EMAIL_BACKEND.endswith('console.EmailBackend'):
        avisos.append(Warning(
            'En producción el correo sigue en la consola: los enlaces de recuperación de contraseña no se envían.',
            hint='Configura Gmail en el .env (MANUAL_DE_INSTALACION.md, sección "Correo").',
            id='accounts.W004',
        ))
    return avisos
