"""
Pruebas de autenticación, permisos y recuperación de contraseña.

Los correos se guardan en un buzón en memoria (Django lo hace solo durante las pruebas):
no se envía ningún correo real. Usuarios y correos son ficticios (dominio example.com).
"""
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import URLPattern, reverse


class AccesoSinSesion(TestCase):
    def test_todas_las_rutas_del_galpon_piden_login(self):
        import Galpon_Proyecto.urls as rutas
        revisadas = 0
        for p in rutas.urlpatterns:
            if not isinstance(p, URLPattern):
                continue
            url = reverse(p.name, args=[1] * len(p.pattern.converters))
            for metodo in ('get', 'post'):
                with self.subTest(url=url, metodo=metodo):
                    r = getattr(self.client, metodo)(url)
                    self.assertEqual(r.status_code, 302, f'{metodo.upper()} {url} -> {r.status_code}')
                    self.assertIn('/login/', r['Location'])
            revisadas += 1
        self.assertGreaterEqual(revisadas, 30)

    def test_paginas_publicas(self):
        for nombre in ('accounts:login', 'accounts:registro', 'accounts:recuperar',
                       'accounts:recuperar_enviado', 'accounts:recuperar_completado'):
            with self.subTest(nombre=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:home')).status_code, 302)


class Permisos(TestCase):
    def setUp(self):
        self.normal = User.objects.create_user('normal', 'n@example.com', 'Clave-segura-123')
        self.client.force_login(self.normal)

    def test_usuario_normal_trabaja_en_los_modulos(self):
        for nombre in ('registrar_produccion', 'registrar_consumo', 'inventario', 'registrar_venta',
                       'vacunacion_lista', 'mortalidad_lista', 'registrar_gasto', 'registrar_alimento',
                       'precios_cubeta'):
            with self.subTest(nombre=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)

    def test_eliminaciones_reservadas_al_administrador(self):
        # El usuario normal vuelve a la lista con un aviso (ya no a la pantalla de login).
        # Que el registro NO se borre se comprueba con datos reales en accounts/test_seguridad.py.
        for nombre in ('eliminar_venta', 'eliminar_alimento', 'eliminar_abono', 'eliminar_produccion',
                       'eliminar_gasto', 'mortalidad_eliminar', 'vacunacion_eliminar'):
            with self.subTest(nombre=nombre):
                r = self.client.post(reverse(nombre, args=[1]), follow=True)
                self.assertNotIn('/login/', r.redirect_chain[-1][0])
                self.assertContains(r, 'Solo un administrador puede eliminar registros.')


class Login(TestCase):
    def test_pantalla_de_login(self):
        r = self.client.get(reverse('accounts:login'))
        cuerpo = r.content.decode().split('<body>')[1]
        self.assertNotIn('Galpón Proyecto', cuerpo)                # sin el nombre en la pantalla
        self.assertContains(r, '<div class="marca" aria-hidden="true">🐔</div>')  # la gallina vuelve
        self.assertContains(r, 'accessibility/accessibility.js')   # accesibilidad se conserva
        self.assertContains(r, '¿Olvidaste tu contraseña?')

    def test_iniciar_y_cerrar_sesion(self):
        User.objects.create_user('ana', 'ana@example.com', 'Clave-segura-123')
        r = self.client.post(reverse('accounts:login'), {'username': 'ana', 'password': 'mala'})
        self.assertContains(r, 'Usuario o contraseña incorrectos.')
        r = self.client.post(reverse('accounts:login'), {'username': 'ana', 'password': 'Clave-segura-123'})
        self.assertRedirects(r, reverse('accounts:home'), fetch_redirect_response=False)
        self.client.get(reverse('accounts:logout'))                       # un enlace (GET) ya no cierra
        self.assertEqual(self.client.get(reverse('registrar_venta')).status_code, 200)
        self.client.post(reverse('accounts:logout'))                      # el botón (POST) sí
        self.assertEqual(self.client.get(reverse('registrar_venta')).status_code, 302)


class Registro(TestCase):
    def setUp(self):
        cache.clear()   # los límites de intentos (seguridad.py) viven en la caché: cada prueba empieza en cero

    def registrar(self, **extra):
        datos = {'username': 'nuevo', 'email': 'Nuevo@Example.com',
                 'password1': 'Clave-segura-123', 'password2': 'Clave-segura-123'}
        datos.update(extra)
        return self.client.post(reverse('accounts:registro'), datos)

    def test_formulario_tiene_correo_y_estilo(self):
        r = self.client.get(reverse('accounts:registro'))
        self.assertContains(r, 'name="email"')
        self.assertContains(r, '.wrap {')            # estilos del diseño (Johan)
        self.assertContains(r, 'accessibility/accessibility.js')

    def test_registro_guarda_el_correo(self):
        self.assertRedirects(self.registrar(), reverse('accounts:login'), fetch_redirect_response=False)
        self.assertEqual(User.objects.get(username='nuevo').email, 'Nuevo@example.com')

    def test_correo_obligatorio_y_valido(self):
        self.assertContains(self.registrar(email=''), 'El correo electrónico es obligatorio.')
        self.assertContains(self.registrar(email='no-es-correo'), 'Escribe un correo electrónico válido.')
        self.assertFalse(User.objects.filter(username='nuevo').exists())

    def test_correo_no_se_repite_entre_cuentas(self):
        User.objects.create_user('existente', 'nuevo@example.com', 'Clave-segura-123')
        self.assertContains(self.registrar(email='NUEVO@EXAMPLE.COM'), 'Ya existe una cuenta con ese correo')
        self.assertFalse(User.objects.filter(username='nuevo').exists())

    def test_usuario_nuevo_puede_recuperar_su_contrasena_cuando_lo_aprueban(self):
        self.registrar()
        self.client.post(reverse('accounts:recuperar'), {'email': 'nuevo@example.com'})
        self.assertEqual(len(mail.outbox), 0)          # pendiente de aprobación: no recibe correo
        User.objects.filter(username='nuevo').update(is_active=True)
        self.client.post(reverse('accounts:recuperar'), {'email': 'nuevo@example.com'})
        self.assertEqual(len(mail.outbox), 1)


class RecuperarContrasena(TestCase):
    def setUp(self):
        cache.clear()   # los límites de intentos (seguridad.py) viven en la caché: cada prueba empieza en cero
        self.user = User.objects.create_user('ana', 'Ana@Example.com', 'Clave-vieja-123')

    def pedir(self, correo):
        return self.client.post(reverse('accounts:recuperar'), {'email': correo})

    def enlace(self):
        self.assertEqual(len(mail.outbox), 1)
        m = re.search(r'https?://[^/\s]+(/recuperar/[^/\s]+/[^/\s]+/)', mail.outbox[0].body)
        self.assertIsNotNone(m, mail.outbox[0].body)
        return m.group(1)

    def test_configuracion_no_envia_correos_reales_por_defecto(self):
        from django.conf import settings
        import core.settings as reales
        self.assertEqual(reales.EMAIL_HOST, 'smtp.gmail.com')
        self.assertEqual(reales.EMAIL_PORT, 587)
        self.assertTrue(reales.EMAIL_USE_TLS)
        self.assertEqual(reales.PASSWORD_RESET_TIMEOUT, 259200)
        self.assertEqual(settings.EMAIL_BACKEND, 'django.core.mail.backends.locmem.EmailBackend')

    def test_asunto_del_correo(self):
        self.pedir('ana@example.com')
        self.assertEqual(mail.outbox[0].subject, 'Restablece tu contraseña de Galpón Proyecto')

    def test_gmail_por_smtp_con_credenciales_de_entorno(self):
        # Simula el servidor de Gmail: no se abre ninguna conexión ni se envía nada.
        from django.test import override_settings
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',
                               EMAIL_HOST='smtp.gmail.com', EMAIL_PORT=587, EMAIL_USE_TLS=True,
                               EMAIL_HOST_USER='cuenta-ficticia@example.com', EMAIL_HOST_PASSWORD='clave-ficticia',
                               DEFAULT_FROM_EMAIL='cuenta-ficticia@example.com'),                 mock.patch('smtplib.SMTP') as smtp:
            self.assertRedirects(self.pedir('ana@example.com'), '/recuperar/enviado/')
        self.assertEqual(smtp.call_count, 1)
        self.assertEqual(smtp.call_args[0], ('smtp.gmail.com', 587))
        self.assertEqual(smtp.call_args[1]['timeout'], 20)
        conexion = smtp.return_value
        conexion.starttls.assert_called_once()
        conexion.login.assert_called_once_with('cuenta-ficticia@example.com', 'clave-ficticia')
        remitente, destinos = conexion.sendmail.call_args[0][:2]
        self.assertEqual((remitente, destinos), ('cuenta-ficticia@example.com', [self.user.email]))

    def test_se_genera_el_correo_con_enlace(self):
        self.assertRedirects(self.pedir('ana@example.com'), '/recuperar/enviado/')
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertIn('restablecer la contraseña', mail.outbox[0].body)
        self.enlace()

    def test_sin_correo_o_inactivo_no_recibe_nada(self):
        self.assertRedirects(self.pedir('nadie@example.com'), '/recuperar/enviado/')
        self.user.is_active = False
        self.user.save()
        self.pedir('ana@example.com')
        self.assertEqual(len(mail.outbox), 0)

    def test_flujo_completo(self):
        self.pedir('ana@example.com')
        r = self.client.get(self.enlace(), follow=True)
        self.assertContains(r, 'Ingresa tu nueva contraseña dos veces.')
        r = self.client.post(r.redirect_chain[-1][0], {'new_password1': 'Nueva-clave-456', 'new_password2': 'Nueva-clave-456'})
        self.assertRedirects(r, '/recuperar/completado/')
        self.assertFalse(self.client.login(username='ana', password='Clave-vieja-123'))
        self.assertTrue(self.client.login(username='ana', password='Nueva-clave-456'))

    def test_enlace_de_un_solo_uso(self):
        self.pedir('ana@example.com')
        enlace = self.enlace()
        r = self.client.get(enlace, follow=True)
        self.client.post(r.redirect_chain[-1][0], {'new_password1': 'Nueva-clave-456', 'new_password2': 'Nueva-clave-456'})
        self.client.logout()
        self.assertContains(self.client.get(enlace, follow=True), 'El enlace es inválido o ya fue usado.')

    def test_vencimiento_del_enlace(self):
        self.pedir('ana@example.com')
        enlace = self.enlace()
        real = PasswordResetTokenGenerator._now
        with mock.patch.object(PasswordResetTokenGenerator, '_now', lambda s: real(s) + timedelta(days=2, hours=23)):
            self.assertContains(self.client.get(enlace, follow=True), 'Ingresa tu nueva contraseña dos veces.')
        self.client.logout()
        with mock.patch.object(PasswordResetTokenGenerator, '_now', lambda s: real(s) + timedelta(days=3, minutes=1)):
            self.assertContains(self.client.get(enlace, follow=True), 'El enlace es inválido o ya fue usado.')

    def test_contrasena_debil_o_distinta(self):
        self.pedir('ana@example.com')
        url = self.client.get(self.enlace(), follow=True).redirect_chain[-1][0]
        for p1, p2 in (('123', '123'), ('Nueva-clave-456', 'Otra-clave-789')):
            self.assertContains(self.client.post(url, {'new_password1': p1, 'new_password2': p2}), 'no coinciden o no cumplen')
        self.assertTrue(User.objects.get(pk=self.user.pk).check_password('Clave-vieja-123'))
