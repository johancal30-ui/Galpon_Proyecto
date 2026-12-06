"""Cierre del proyecto: aviso de consumo anómalo, páginas en modo estándar, caché de producción, correo (T8)
y correo de las cuentas existentes (T9). Sin credenciales reales: correos de example.com.
"""
import io
import json
import os
import subprocess
import sys
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.checks import revisar_correo, revisar_correo_produccion
from .models import Alimento, Lote, RegistroConsumo
from .test_integracion import BaseGalpon


class AvisoDeConsumoAnomalo(BaseGalpon):
    """El rango 80-130 g por gallina al día ya se calculaba (es_consumo_anomalo) pero no se mostraba."""

    def setUp(self):
        super().setUp()
        Lote.objects.create(nombre='Ponedoras', etapa='iniciador', cantidad_inicial=400,
                            fecha_ingreso=timezone.localdate())
        Alimento.objects.create(tipo='iniciador', cantidad_bultos=10, kilos_por_bulto=40,
                                costo_unitario=Decimal('90000'), proveedor='Proveedor prueba')

    def consumir(self, bultos):
        return self.client.post(reverse('registrar_consumo'), {
            'tipo_alimento': 'iniciador', 'bultos_consumidos': bultos, 'gallinas_alimentadas': '400'}, follow=True)

    def test_consumo_normal_sin_aviso(self):
        r = self.consumir('1')                     # 40 kg / 400 gallinas = 100 g
        self.assertEqual(RegistroConsumo.objects.get().consumo_gramos_por_gallina, 100.0)
        self.assertContains(r, 'Registro guardado')
        self.assertNotContains(r, 'Revisa este registro')
        self.assertNotContains(r, 'class="consumo-anomalo"')
        self.assertNotContains(r, 'class="nota-anomalo"')

    def test_consumo_anomalo_avisa_pero_guarda(self):
        r = self.consumir('2')                     # 80 kg / 400 gallinas = 200 g
        self.assertEqual(RegistroConsumo.objects.count(), 1)   # es un aviso, no un bloqueo
        self.assertContains(r, 'Registro guardado')
        self.assertContains(r, 'Revisa este registro: 200.0 g por gallina al día')
        self.assertContains(r, 'class="consumo-anomalo"')      # marca en la tabla
        self.assertContains(r, 'class="nota-anomalo"')         # leyenda bajo la tabla

    def test_la_marca_no_aparece_en_registros_normales(self):
        self.consumir('1')
        r = self.client.get(reverse('registrar_consumo'))
        self.assertNotContains(r, 'class="consumo-anomalo"')
        self.assertNotContains(r, 'class="nota-anomalo"')


class PaginasEnModoEstandar(BaseGalpon):
    """Inventario y consumo no tenían <!DOCTYPE html>: el navegador las mostraba en modo de compatibilidad."""

    def test_inventario_y_consumo_empiezan_con_doctype(self):
        for nombre in ('inventario', 'registrar_consumo'):
            html = self.client.get(reverse(nombre)).content.decode().lstrip()
            self.assertTrue(html.startswith('<!DOCTYPE html>'), nombre)

    def test_conservan_el_aspecto_del_modo_anterior(self):
        # Reglas que reproducen el modo anterior (comprobado con capturas: mismos píxeles)
        html = self.client.get(reverse('inventario')).content.decode()
        self.assertIn('form { margin-bottom: 1em; }', html)
        self.assertIn('.inventario-container table { line-height: normal; }', html)


def leer_configuracion(**entorno):
    """Carga core.settings en otro proceso con las variables de entorno dadas (así se prueba el .env)."""
    codigo = ('import django, json, os; os.environ["DJANGO_SETTINGS_MODULE"] = "core.settings"; django.setup(); '
              'from django.conf import settings as s; '
              'print(json.dumps({"cache": s.CACHES["default"]["BACKEND"], "clave_correo": len(s.EMAIL_HOST_PASSWORD)}))')
    env = {**os.environ, **{k: v for k, v in entorno.items() if v is not None}}
    for k in [k for k, v in entorno.items() if v is None] + ['DJANGO_SETTINGS_MODULE']:
        env.pop(k, None)      # None = variable ausente (se usa el valor por defecto o el del .env)
    salida = subprocess.run([sys.executable, '-c', codigo], cwd=settings.BASE_DIR, env=env,
                            capture_output=True, text=True, timeout=120)
    if salida.returncode:
        raise AssertionError(salida.stderr[-800:])
    return json.loads(salida.stdout.strip().splitlines()[-1])


class ConfiguracionDeProduccion(SimpleTestCase):
    def test_produccion_usa_cache_compartida_por_defecto(self):
        # Con varios procesos, el límite de intentos de inicio de sesión solo funciona con una caché compartida
        env_local = settings.BASE_DIR / '.env'
        if env_local.exists() and 'CACHE_COMPARTIDA=' in env_local.read_text(encoding='utf-8', errors='ignore'):
            self.skipTest('El .env de este computador elige la caché; el valor por defecto no aplica')
        self.assertTrue(leer_configuracion(DEBUG='False', CACHE_COMPARTIDA=None)['cache'].endswith('FileBasedCache'))

    def test_desarrollo_usa_memoria_y_se_puede_elegir(self):
        self.assertTrue(leer_configuracion(DEBUG='True', CACHE_COMPARTIDA='memoria')['cache'].endswith('LocMemCache'))
        self.assertTrue(leer_configuracion(DEBUG='False', CACHE_COMPARTIDA='base_de_datos')['cache']
                        .endswith('DatabaseCache'))

    def test_quita_los_espacios_de_la_contrasena_de_aplicacion(self):
        # Google la muestra en 4 grupos: "abcd efgh ijkl mnop" (valor ficticio)
        self.assertEqual(leer_configuracion(EMAIL_HOST_PASSWORD='abcd efgh ijkl mnop')['clave_correo'], 16)


class ConfiguracionDelCorreo(SimpleTestCase):
    SMTP = 'django.core.mail.backends.smtp.EmailBackend'

    @override_settings(EMAIL_BACKEND=SMTP, EMAIL_HOST_USER='', EMAIL_HOST_PASSWORD='')
    def test_avisa_si_falta_la_cuenta_de_gmail(self):
        self.assertEqual([a.id for a in revisar_correo(None)], ['accounts.W003'])

    @override_settings(EMAIL_BACKEND=SMTP, EMAIL_HOST_USER='galpon@example.com', EMAIL_HOST_PASSWORD='x' * 16)
    def test_sin_aviso_con_la_configuracion_completa(self):
        self.assertEqual(revisar_correo(None), [])

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend', EMAIL_HOST_USER='',
                       EMAIL_HOST_PASSWORD='')
    def test_la_consola_en_desarrollo_no_es_un_error(self):
        self.assertEqual(revisar_correo(None), [])

    @override_settings(DEBUG=False, EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend')
    def test_produccion_con_correo_en_consola_avisa(self):
        self.assertEqual([a.id for a in revisar_correo_produccion(None)], ['accounts.W004'])


class CorreosDeLasCuentas(TestCase):
    """T9: completar el correo de las cuentas existentes sin inventarlo y sin tocar nada más."""

    def setUp(self):
        self.sin = User.objects.create_user('sin_correo', '', 'Clave-prueba-123')
        self.con = User.objects.create_user('con_correo', 'ocupado@example.com', 'Clave-prueba-123')

    def correr(self, *args):
        salida = io.StringIO()
        call_command('correos_usuarios', *args, stdout=salida)
        return salida.getvalue()

    def test_lista_sin_mostrar_correos(self):
        texto = self.correr()
        self.assertIn('sin_correo', texto)
        self.assertNotIn('con_correo', texto)
        self.assertNotIn('ocupado@example.com', texto)

    def test_simula_por_defecto(self):
        self.assertIn('SIMULACIÓN', self.correr('--usuario', 'sin_correo', '--correo', 'nuevo@example.com'))
        self.sin.refresh_from_db()
        self.assertEqual(self.sin.email, '')

    def test_aplica_solo_el_correo(self):
        clave, superusuario, activo = self.sin.password, self.sin.is_superuser, self.sin.is_active
        self.correr('--usuario', 'sin_correo', '--correo', ' nuevo@example.com ', '--aplicar')
        self.sin.refresh_from_db()
        self.assertEqual(self.sin.email, 'nuevo@example.com')
        self.assertEqual((self.sin.password, self.sin.is_superuser, self.sin.is_active),
                         (clave, superusuario, activo))

    def test_rechaza_formato_invalido_duplicado_y_cuenta_inexistente(self):
        with self.assertRaisesMessage(CommandError, 'formato'):
            self.correr('--usuario', 'sin_correo', '--correo', 'no-es-un-correo', '--aplicar')
        with self.assertRaisesMessage(CommandError, 'otra cuenta'):
            self.correr('--usuario', 'sin_correo', '--correo', 'OCUPADO@example.com', '--aplicar')
        with self.assertRaisesMessage(CommandError, 'No existe'):
            self.correr('--usuario', 'nadie', '--correo', 'a@example.com', '--aplicar')
        with self.assertRaisesMessage(CommandError, 'juntos'):
            self.correr('--usuario', 'sin_correo')
        self.sin.refresh_from_db()
        self.assertEqual(self.sin.email, '')


@override_settings(DEBUG=False)
class MoverGallinasConDatosManipulados(BaseGalpon):
    """Encontrado al enviar datos inválidos a todos los formularios: un id de grupo no numérico daba error 500."""

    def test_id_de_grupo_invalido_no_da_error(self):
        self.client.raise_request_exception = False
        lote = Lote.objects.create(nombre='Grupo', etapa='iniciador', cantidad_inicial=10,
                                   fecha_ingreso=timezone.localdate())
        for valor in ('', 'abc', 'NaN', '1e309', '٣', "' OR 1=1 --"):
            r = self.client.post(reverse('mover_lote_etapa'), {'lote': valor, 'etapa': 'engorde', 'cantidad': '1'},
                                 follow=True)
            self.assertEqual(r.status_code, 200, valor)
            self.assertContains(r, 'Selecciona un grupo de gallinas')
        lote.refresh_from_db()
        self.assertEqual((lote.etapa, lote.cantidad_inicial), ('iniciador', 10))
