# Manual de instalación — Galpón Proyecto

## 1. Requisitos

| Necesario | Versión probada | Notas |
|---|---|---|
| Python | 3.12 | En Windows, marcar "Add Python to PATH" al instalar |
| Git | cualquiera reciente | |
| Navegador | Chrome, Edge o Firefox | |
| Espacio | ~200 MB | Con el entorno virtual |

Las dependencias están en `requirements.txt`: Django 5.2, openpyxl (Excel), python-decouple (`.env`), PyMySQL y
otras. Todas son gratuitas. No hace falta ningún servicio de pago.

## 2. Instalación (Windows, PowerShell)

```powershell
git clone <url-del-repositorio> Galpon_Proyecto
cd Galpon_Proyecto
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
En Linux o Mac, `source venv/bin/activate` en lugar de `venv\Scripts\activate`.

Si PowerShell no deja activar el entorno: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## 3. Configuración: archivo `.env`

1. Copiar `.env.example` como `.env`, en la misma carpeta que `manage.py`.
2. **SECRET_KEY**: generar una nueva y pegarla en `SECRET_KEY=`:
   ```powershell
   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```
   No uses la clave que estuvo en `core/settings.py` hasta octubre: es pública en el historial de Git.
   `python manage.py check` avisa (`accounts.W001`) si la clave es esa o es insegura.
3. **Modo de desarrollo**: en tu computador pon `DEBUG=True`. **Desde la etapa 6, si falta, vale `False`**, que es
   lo seguro para un servidor. Con `DEBUG=False`, `runserver` no muestra los estilos ni las imágenes.
4. El archivo `.env` **nunca** se sube a Git: ya está en `.gitignore`.

## 4. Base de datos

```powershell
python manage.py migrate
python manage.py createsuperuser     # el primer administrador
```
- Las cuentas que se crean desde la pantalla de registro quedan **esperando la aprobación** del administrador
  (ver MANUAL_DE_ADMINISTRADOR.md).
- Para una base que ya tiene datos: **respaldo primero** (sección 9) y luego `python manage.py migrate`.

## 5. Ejecutar

```powershell
python manage.py runserver
```
Abrir http://127.0.0.1:8000/. Para que lo vean otros equipos de la misma red:
- `python manage.py runserver 0.0.0.0:8000`
- Agregar la IP del computador a `ALLOWED_HOSTS` en el `.env`.

## 6. Pruebas

```powershell
python manage.py check
python manage.py test
```
Esta rama tiene 135 pruebas automáticas, todas aprobadas. En un PC modesto tardan unos 6 minutos:
crear la base de pruebas es lo más lento. Ejecuta una sola cosa pesada a la vez.

## 7. Correo para recuperar la contraseña (Gmail, gratis)

Sin configurarlo, el correo de recuperación se imprime en la terminal y **no se envía**. Para enviarlo de verdad:
1. En la cuenta de Gmail del galpón, activa la **verificación en dos pasos**.
2. Crea una **contraseña de aplicación** en https://myaccount.google.com/apppasswords. Google la muestra como
   16 letras en 4 grupos; puedes pegarla con o sin espacios (el sistema los quita).
3. En el `.env`:
   ```
   EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
   EMAIL_HOST_USER=correo_del_galpon@gmail.com
   EMAIL_HOST_PASSWORD=la_contraseña_de_aplicacion
   DEFAULT_FROM_EMAIL=Galpón Proyecto <correo_del_galpon@gmail.com>
   ```
4. `python manage.py check`: si falta el usuario o la contraseña, avisa con `accounts.W003`.
5. Prueba enviando **un** correo a tu propia cuenta: `python manage.py sendtestemail tu_correo@gmail.com`.
   Si llega, la recuperación de contraseña ya funciona. Si no, el error aparece en la terminal: revisa el paso 1,
   la contraseña de aplicación y la conexión a internet.

**Estado:** la configuración está lista y probada con un servidor simulado. **El envío real no se ha hecho**:
necesita la cuenta del galpón.

Nunca escribas la contraseña en el código ni en un documento: solo en el `.env`.

## 8. Publicar en un servidor (producción)

En el `.env` del servidor:
```
DEBUG=False
SECRET_KEY=<una clave nueva, distinta de la de desarrollo>
ALLOWED_HOSTS=midominio.com
CSRF_TRUSTED_ORIGINS=https://midominio.com
USAR_HTTPS=True
SECURE_HSTS_SECONDS=3600
# Gmail (sección 7): sin esto check --deploy avisa con accounts.W004
```
Luego:
```
python manage.py migrate
python manage.py collectstatic         # copia estilos e imágenes a staticfiles/
python manage.py check --deploy        # con Gmail configurado solo quedan 2 avisos opcionales de HSTS
```
Notas:
- `runserver` es solo para desarrollo. En un servidor se usa un servidor WSGI: `waitress` en Windows o
  `gunicorn` en Linux, detrás de un servidor web que sirva `staticfiles/` y el HTTPS.
- Límite de intentos con varios procesos: con `DEBUG=False` los contadores se guardan por defecto en la carpeta
  `.cache_galpon` (fuera de Git), que comparten todos los procesos del servidor. No hay que configurar nada.
  Alternativas en el `.env`: `CACHE_COMPARTIDA=base_de_datos` (luego `python manage.py createcachetable`) o
  `CACHE_COMPARTIDA=memoria` (solo con un proceso).

## 9. Respaldo y recuperación

- **Respaldo**: con el servidor cerrado, copia `db.sqlite3` fuera de la carpeta del proyecto y anota su huella
  (`Get-FileHash db.sqlite3 -Algorithm SHA256`).
- **Recuperación**: con el servidor cerrado, copia el respaldo como `db.sqlite3` y comprueba la huella.
- Nunca uses `migrate` hacia atrás para "volver": se pierden datos de otras migraciones.

## 10. Errores frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| `UndefinedValueError: SECRET_KEY not found` | Falta el `.env` o la línea `SECRET_KEY` | Paso 3 |
| La página sale sin colores ni imágenes | `DEBUG=False` en desarrollo | `DEBUG=True` en el `.env` |
| `DisallowedHost` / "Bad Request (400)" | La dirección no está en `ALLOWED_HOSTS` | Agregarla en el `.env` |
| "CSRF verification failed" (403) | Formulario abierto antes de que caducara la sesión, o dominio no autorizado | Recargar la página; en producción revisar `CSRF_TRUSTED_ORIGINS` |
| "Tu cuenta aún no ha sido aprobada" | Cuenta nueva sin aprobar | El administrador la activa |
| "Demasiados intentos fallidos" | 5 fallos seguidos | Esperar 15 minutos o recuperar la contraseña |
| La sesión se cierra sola | 15 minutos sin actividad (a propósito) | Volver a entrar |
| No llega el correo de recuperación | Gmail no configurado (sale en la terminal; `check` avisa con W003/W004), cuenta sin correo, o más de 3 solicitudes en una hora | Sección 7 y MANUAL_DE_ADMINISTRADOR.md |
| `database is locked` | Otro programa tiene abierta la base (un visor de SQLite, por ejemplo) | Cerrarlo. La aplicación ya espera hasta 20 s su turno |
| `No module named ...` | Entorno virtual sin activar o sin instalar | `venv\Scripts\activate` y `pip install -r requirements.txt` |
| `You have unapplied migrations` | Base sin migrar | Respaldo y luego `python manage.py migrate` |
