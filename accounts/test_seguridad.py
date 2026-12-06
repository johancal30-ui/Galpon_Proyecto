"""Etapa 4: permisos en el servidor, límite de intentos, aprobación de cuentas, cierre de sesión,
sesión por inactividad, configuración y fallo del correo. Usuarios y correos ficticios."""
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from Galpon_Proyecto.models import (Abono, Alimento, Cliente, GastoOperativo, Lote, RegistroMortalidad,
                                    RegistroProduccion, RegistroVacunacion, TipoCubeta, Venta)

CLAVE = 'Clave-segura-123'


class Permisos(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('jefe', 'jefe@example.com', CLAVE)
        self.normal = User.objects.create_user('normal', 'normal@example.com', CLAVE)
        hoy = timezone.localdate()
        self.client.force_login(self.admin)
        a = TipoCubeta.objects.get(nombre='A')
        self.client.post(reverse('registrar_produccion'),
                         {'fecha': hoy.isoformat(), 'cantidad_huevos_rotos': '0', f'huevos_{a.id}': '300'})
        cliente = Cliente.objects.create(nombre='Cliente prueba')
        lote = Lote.objects.create(nombre='Lote', etapa='iniciador', cantidad_inicial=50, fecha_ingreso=hoy)
        self.objetos = {
            'eliminar_produccion': RegistroProduccion.objects.get(),
            'eliminar_venta': Venta.objects.create(fecha=hoy, cliente=cliente, tipo=a, cantidad_cubetas=1,
                                                   cantidad_huevos=30, precio_unitario=Decimal('12000')),
            'eliminar_abono': Abono.objects.create(cliente=cliente, fecha=hoy, monto=Decimal('1000')),
            'eliminar_alimento': Alimento.objects.create(tipo='engorde', cantidad_bultos=1, kilos_por_bulto=40,
                                                         costo_unitario=Decimal('1000'), proveedor='P'),
            'eliminar_gasto': GastoOperativo.objects.create(categoria='otro', descripcion='x', monto=Decimal('1')),
            'mortalidad_eliminar': RegistroMortalidad.objects.create(lote=lote, fecha=hoy, cantidad=1),
            'vacunacion_eliminar': RegistroVacunacion.objects.create(lote=lote, fecha_aplicacion=hoy,
                                                                     vacuna='newcastle', gallinas_vacunadas=10),
        }

    def test_usuario_normal_no_elimina_ni_con_post_directo(self):
        self.client.force_login(self.normal)
        for nombre, obj in self.objetos.items():
            with self.subTest(nombre=nombre):
                self.client.get(reverse(nombre, args=[obj.pk]))
                self.client.post(reverse(nombre, args=[obj.pk]))
                self.assertTrue(type(obj).objects.filter(pk=obj.pk).exists())

    def test_administrador_si_elimina(self):
        orden = ['eliminar_abono', 'eliminar_venta', 'eliminar_produccion', 'eliminar_alimento',
                 'eliminar_gasto', 'mortalidad_eliminar', 'vacunacion_eliminar']
        for nombre in orden:
            obj = self.objetos[nombre]
            with self.subTest(nombre=nombre):
                self.assertEqual(self.client.post(reverse(nombre, args=[obj.pk])).status_code, 302)
                self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())

    def test_botones_eliminar_solo_para_administrador(self):
        paginas = ['registrar_produccion', 'registrar_gasto', 'mortalidad_lista', 'vacunacion_lista',
                   'registrar_venta', 'registrar_alimento']
        for nombre in paginas:
            with self.subTest(pagina=nombre, usuario='admin'):
                self.assertContains(self.client.get(reverse(nombre)), 'accion eliminar')
        self.client.force_login(self.normal)
        for nombre in paginas:
            with self.subTest(pagina=nombre, usuario='normal'):
                r = self.client.get(reverse(nombre))
                self.assertEqual(r.status_code, 200)
                self.assertNotContains(r, 'accion eliminar')


class LimiteDeIntentos(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user('ana', 'ana@example.com', CLAVE)

    def entrar(self, clave, usuario='ana', ip='10.0.0.1'):
        return self.client.post(reverse('accounts:login'), {'username': usuario, 'password': clave},
                                REMOTE_ADDR=ip)

    def test_bloqueo_tras_5_fallos_incluso_con_la_clave_correcta(self):
        for _ in range(5):
            self.assertContains(self.entrar('mala'), 'Usuario o contraseña incorrectos.')
        r = self.entrar(CLAVE)
        self.assertContains(r, 'Demasiados intentos fallidos. Espera 15 minutos')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_otra_ip_no_queda_bloqueada(self):
        for _ in range(5):
            self.entrar('mala')
        self.assertEqual(self.entrar(CLAVE, ip='10.0.0.2').status_code, 302)

    def test_el_bloqueo_vence_a_los_15_minutos(self):
        import time as reloj
        for _ in range(5):
            self.entrar('mala')
        ahora = reloj.time()
        with mock.patch('accounts.seguridad.time.time', return_value=ahora + 15 * 60 + 1):
            self.assertEqual(self.entrar(CLAVE).status_code, 302)

    def test_acierto_reinicia_el_contador(self):
        for _ in range(4):
            self.entrar('mala')
        self.assertEqual(self.entrar(CLAVE).status_code, 302)
        self.client.post(reverse('accounts:logout'))
        for _ in range(4):
            self.entrar('mala')
        self.assertEqual(self.entrar(CLAVE).status_code, 302)

    def test_limite_por_ip_con_usuarios_distintos(self):
        for i in range(20):
            self.entrar('mala', usuario=f'inventado{i}')
        self.assertContains(self.entrar(CLAVE), 'Demasiados intentos fallidos')


class AprobacionDeCuentas(TestCase):
    def setUp(self):
        cache.clear()

    def registrar(self):
        return self.client.post(reverse('accounts:registro'), {
            'username': 'nuevo', 'email': 'nuevo@example.com', 'password1': CLAVE, 'password2': CLAVE},
            follow=True)

    def test_cuenta_nueva_espera_aprobacion(self):
        self.assertContains(self.registrar(), 'Un administrador debe aprobarla')
        self.assertFalse(User.objects.get(username='nuevo').is_active)
        r = self.client.post(reverse('accounts:login'), {'username': 'nuevo', 'password': CLAVE})
        self.assertContains(r, 'Tu cuenta aún no ha sido aprobada por un administrador.')
        # Con una clave equivocada no se revela que la cuenta existe
        r = self.client.post(reverse('accounts:login'), {'username': 'nuevo', 'password': 'otra'})
        self.assertContains(r, 'Usuario o contraseña incorrectos.')

    def test_aprobada_puede_entrar(self):
        self.registrar()
        User.objects.filter(username='nuevo').update(is_active=True)
        r = self.client.post(reverse('accounts:login'), {'username': 'nuevo', 'password': CLAVE})
        self.assertEqual(r.status_code, 302)

    def test_cuentas_existentes_no_cambian(self):
        User.objects.create_user('antigua', 'antigua@example.com', CLAVE)   # creada como antes
        r = self.client.post(reverse('accounts:login'), {'username': 'antigua', 'password': CLAVE})
        self.assertEqual(r.status_code, 302)

    def test_aviso_de_pendientes_solo_para_administrador(self):
        self.registrar()
        normal = User.objects.create_user('normal', 'normal@example.com', CLAVE)
        self.client.force_login(normal)
        self.assertNotContains(self.client.get(reverse('accounts:home')), 'por aprobar')
        self.client.force_login(User.objects.create_superuser('jefe', 'jefe@example.com', CLAVE))
        r = self.client.get(reverse('accounts:home'))
        self.assertContains(r, '1 cuenta por aprobar')
        self.assertContains(r, '/admin/auth/user/?is_active__exact=0')


class CierreDeSesion(TestCase):
    def test_boton_post_con_csrf(self):
        self.client.force_login(User.objects.create_user('ana', 'ana@example.com', CLAVE))
        r = self.client.get(reverse('accounts:home'))
        self.assertContains(r, '<form class="form-salir" method="post" action="/cierre/">')
        self.assertContains(r, 'csrfmiddlewaretoken')

    def test_post_sin_token_csrf_es_rechazado(self):
        from django.test import Client
        c = Client(enforce_csrf_checks=True)
        c.force_login(User.objects.create_user('ana', 'ana@example.com', CLAVE))
        self.assertEqual(c.post(reverse('accounts:logout')).status_code, 403)
        self.assertEqual(c.get(reverse('registrar_venta')).status_code, 200)   # sigue con sesión


class SesionPorInactividad(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user('ana', 'ana@example.com', CLAVE))

    def escrituras_de_sesion(self):
        with CaptureQueriesContext(connection) as q:
            self.client.get(reverse('registrar_venta'))
        return sum(1 for x in q.captured_queries
                   if 'django_session' in x['sql'] and x['sql'].split()[0] in ('INSERT', 'UPDATE'))

    def test_no_escribe_la_sesion_en_cada_clic(self):
        self.escrituras_de_sesion()                         # primera: renueva
        self.assertEqual(self.escrituras_de_sesion(), 0)    # inmediatamente después: no escribe

    def test_renueva_si_hay_actividad_y_conserva_15_minutos(self):
        import time as reloj
        self.escrituras_de_sesion()
        with mock.patch('accounts.middleware.time.time', return_value=reloj.time() + 31):
            self.assertEqual(self.escrituras_de_sesion(), 1)
        self.assertEqual(settings.SESSION_COOKIE_AGE, 900)
        self.assertEqual(self.client.session.get_expiry_age(), 900)

    def test_sesion_vencida_pide_login(self):
        from django.contrib.sessions.models import Session
        Session.objects.update(expire_date=timezone.now() - timezone.timedelta(seconds=1))
        r = self.client.get(reverse('registrar_venta'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r['Location'])


class Configuracion(TestCase):
    def test_cookies_y_cabeceras(self):
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, 'Lax')
        self.assertEqual(settings.X_FRAME_OPTIONS, 'DENY')
        r = self.client.get(reverse('accounts:login'))
        self.assertEqual(r['X-Frame-Options'], 'DENY')
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')

    def test_host_no_permitido_es_rechazado(self):
        self.assertEqual(self.client.get(reverse('accounts:login'), HTTP_HOST='atacante.example').status_code, 400)

    def test_secret_key_viene_del_entorno(self):
        self.assertGreaterEqual(len(settings.SECRET_KEY), 40)
        self.assertNotIn('django-insecure', settings.SECRET_KEY)


class FalloDelCorreo(TestCase):
    def setUp(self):
        cache.clear()

    def test_si_gmail_falla_no_hay_error_ni_se_revela_el_correo(self):
        import smtplib
        User.objects.create_user('ana', 'ana@example.com', CLAVE)
        with mock.patch('django.core.mail.EmailMultiAlternatives.send',
                        side_effect=smtplib.SMTPAuthenticationError(535, b'Credenciales')), \
                self.assertLogs('django.contrib.auth', level='ERROR'):
            r = self.client.post(reverse('accounts:recuperar'), {'email': 'ana@example.com'})
        self.assertRedirects(r, '/recuperar/enviado/')
