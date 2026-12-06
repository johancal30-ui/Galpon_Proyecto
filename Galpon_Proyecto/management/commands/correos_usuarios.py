"""Correo de las cuentas existentes (para que puedan recuperar su contraseña). Decisión T9.

Uso:
  python manage.py correos_usuarios
      Solo lectura: lista las cuentas SIN correo. No muestra los correos existentes.
  python manage.py correos_usuarios --usuario NOMBRE --correo DIRECCION
      Simula la asignación (no guarda nada).
  python manage.py correos_usuarios --usuario NOMBRE --correo DIRECCION --aplicar
      Guarda el correo. La dirección la debe dar el propio usuario: nunca se inventa.

Reglas: formato de correo válido; la misma dirección no puede estar en dos cuentas (la recuperación enviaría el
enlace de las dos); solo cambia el campo de correo, nunca permisos ni contraseñas.
"""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email


class Command(BaseCommand):
    help = 'Lista las cuentas sin correo y asigna un correo dado por el usuario (simula por defecto).'

    def add_arguments(self, parser):
        parser.add_argument('--usuario', help='Nombre de usuario de la cuenta')
        parser.add_argument('--correo', help='Correo que dio el propio usuario')
        parser.add_argument('--aplicar', action='store_true', help='Guardar (sin esto solo simula)')

    def handle(self, *args, usuario=None, correo=None, aplicar=False, **opts):
        User = get_user_model()
        if not usuario and not correo:
            sin_correo = User.objects.filter(email='').order_by('username')
            total = User.objects.count()
            self.stdout.write(f'Cuentas: {total}. Sin correo: {sin_correo.count()}.')
            for u in sin_correo:
                estado = 'activa' if u.is_active else 'inactiva'
                rol = 'administrador' if u.is_superuser else 'usuario'
                self.stdout.write(f'  - {u.username} ({rol}, {estado})')
            if sin_correo.exists():
                self.stdout.write('Pide a cada persona su correo y usa --usuario y --correo.')
            return
        if not (usuario and correo):
            raise CommandError('Indica --usuario y --correo juntos.')

        correo = correo.strip()
        try:
            validate_email(correo)
        except ValidationError:
            raise CommandError('El correo no tiene un formato válido.')
        try:
            cuenta = User.objects.get(username=usuario)
        except User.DoesNotExist:
            raise CommandError(f'No existe la cuenta "{usuario}".')
        if User.objects.filter(email__iexact=correo).exclude(pk=cuenta.pk).exists():
            raise CommandError('Ese correo ya está en otra cuenta: cada correo debe ser de una sola cuenta.')
        if cuenta.email.lower() == correo.lower():
            self.stdout.write(f'La cuenta "{usuario}" ya tiene ese correo. Nada que hacer.')
            return

        accion = 'reemplazaría su correo actual' if cuenta.email else 'no tenía correo'
        if not aplicar:
            self.stdout.write(f'SIMULACIÓN: la cuenta "{usuario}" ({accion}) quedaría con el correo indicado. '
                              f'Agrega --aplicar para guardarlo.')
            return
        cuenta.email = correo
        cuenta.save(update_fields=['email'])
        self.stdout.write(self.style.SUCCESS(f'Correo guardado en la cuenta "{usuario}".'))
