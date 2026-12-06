# Seguridad — Galpón Proyecto

Estado al cierre definitivo del proyecto (rama `integracion`, sin push).
- Las cuentas reales no se modificaron: ningún usuario existente cambió de permisos ni de estado.
- Todo es gratuito y sin dependencias nuevas. Pillow se actualizó a 13.0.0 por vulnerabilidades conocidas.

| # | Medida | Estado |
|---|---|---|
| 1.1 | Configuración por entorno: `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, HTTPS y cookies | ✅ Etapa 4 |
| 1.2 | Límite de intentos de inicio de sesión | ✅ Etapa 4 · **compartido entre procesos por defecto en producción** (cierre) |
| 1.3 | Cerrar sesión solo con POST + CSRF | ✅ Etapa 4 |
| 1.4 | Sesión de 15 minutos de inactividad | ✅ Etapa 4 (sin escribir en la base en cada clic) |
| 1.5 | `DEBUG` falso por defecto | ✅ **Etapa 6** (desarrollo: `DEBUG=True` en el `.env`) |
| 1.6 | Aviso si se usa la SECRET_KEY publicada o una insegura (`accounts.W001`) | ✅ **Etapa 6** |
| 1.7 | Cambio de SECRET_KEY sin cortar sesiones (`SECRET_KEY_FALLBACKS`) | ✅ **Etapa 6** |
| 1.8 | Límite de solicitudes de recuperación de contraseña | ✅ **Etapa 6** |
| 1.9 | Excel: los textos que empiezan por "=" no se convierten en fórmulas | ✅ **Etapa 6** |
| 1.10 | Dependencias sin vulnerabilidades conocidas (pip-audit) | ✅ **Etapa 6** |
| 1.11 | Ruta del panel de administración configurable | ⏸ Opcional |
| 1.12 | Datos inválidos en todos los formularios (1.104 peticiones manipuladas) | ✅ Cierre: se corrigió el único error 500 encontrado |
| 1.13 | Contraseñas de las cuentas de prueba compartidas antes | ✅ Cierre: sustituidas en el servidor de pruebas e inutilizadas en las demás copias |
| 2.1 | Aprobación de cuentas nuevas por el administrador | ✅ Etapa 4 |
| 2.2 | Eliminar: solo el administrador, en el servidor y en los botones | ✅ Etapa 4 |
| 2.3 | Roles más finos ("Encargado", "Consulta") | ⏸ Propuesta |
| 3.1 | Sacar las bases de datos de Git | ✅ En la rama `entrega-main` ya no se rastrean |
| 3.2 | Correo en las cuentas existentes | 🟡 Comando `correos_usuarios` listo; faltan los correos de cada persona (T9) |
| 3.3 | Contraseñas y clave antigua en el historial de Git | 🟡 Documentado (sección 3); no se reescribe el historial |
| 4 | Recuperación de contraseña por Gmail | ✅ Preparada, con avisos `accounts.W003`/`W004` · ⏸ **falta la prueba de envío real** (T8) |

---

## 1. Implementado

### 1.1 Configuración (`core/settings.py`, `.env`)
- Todo lo sensible se lee del `.env`, que nunca se sube a Git.
- `DEBUG` vale `False` si no se indica.
- Cookie de sesión `HttpOnly` y `SameSite=Lax`.
- `X-Frame-Options: DENY`, `nosniff` y `Referrer-Policy: same-origin`.
- Con `USAR_HTTPS=True`: cookies `Secure`, redirección a HTTPS y HSTS.
- `python manage.py check --deploy` con la configuración de producción deja solo 2 avisos opcionales de HSTS:
  subdominios y lista de precarga. Se dejan apagados porque dependen del dominio.

### 1.2 Límite de intentos (`accounts/seguridad.py`)
- 5 fallos con el mismo usuario desde la misma IP, o 20 fallos desde una IP, bloquean 15 minutos.
- Usa solo `REMOTE_ADDR`: la cabecera `X-Forwarded-For` la puede inventar cualquiera.
- **Varios procesos en producción.** Una caché en memoria haría que cada proceso contara sus propios intentos.
  Por eso, con `DEBUG=False`, los contadores se guardan por defecto en la carpeta `.cache_galpon`, compartida por
  todos los procesos. No hay que configurar nada.
  - En desarrollo (`DEBUG=True`) siguen en memoria, porque `runserver` es un solo proceso.
  - Otras opciones: `CACHE_COMPARTIDA=base_de_datos` (más `python manage.py createcachetable`) o
    `CACHE_COMPARTIDA=memoria`.
  - `check --deploy` avisa (`accounts.W002`) si en producción se eligió la memoria.
- Limitación conocida: con una caché compartida, el conteo no es atómico. Varios intentos exactamente simultáneos
  podrían sumar uno menos. No cambia la protección en la práctica.
- Detrás de un proxy, `REMOTE_ADDR` sería la del proxy. En ese caso hay que configurar el proxy para pasar la IP
  real de forma confiable.

### 1.3 Recuperación de contraseña (`accounts/views.py`)
- **Probado** con un buzón simulado y con un servidor SMTP simulado. Las pruebas automáticas cubren:
  - el enlace de un solo uso, que vence a los 3 días (`PASSWORD_RESET_TIMEOUT`);
  - que queda inválido tras cambiar la contraseña;
  - que un correo que no existe, o una cuenta inactiva, no recibe nada, sin revelarlo;
  - las contraseñas débiles, que se rechazan;
  - que un fallo de Gmail no muestra error y queda en el registro;
  - las solicitudes repetidas: máximo 3 por correo y 10 por IP cada hora, siempre con la misma respuesta.
- **No verificado**: el envío real por Gmail. Necesita la cuenta del galpón y su contraseña de aplicación.
  Instrucciones: MANUAL_DE_INSTALACION.md, sección 7.
- `python manage.py check` avisa si el correo está a medio configurar:
  - `accounts.W003`: SMTP sin usuario o sin contraseña;
  - `accounts.W004`, con `--deploy`: producción con el correo en la consola.
- La contraseña de aplicación se acepta con los espacios con que la muestra Google.

### 1.4 Permisos (`Galpon_Proyecto/permisos.py`)
- Administrador = `is_superuser`.
- Los 7 borrados exigen administrador en el servidor: un POST directo de un usuario normal se rechaza.
- Un usuario normal no entra a `/admin/`.
- Una cuenta desactivada pierde la sesión que tuviera abierta.
- Las pruebas cubren estos casos y también CSRF en los formularios de datos e inyección SQL en las búsquedas.

### 1.5 Otros controles revisados en la etapa 6
- **XSS**: ninguna plantilla usa `|safe` con datos de usuarios. El JavaScript usa `textContent`.
- **Inyección SQL**: todo pasa por el ORM. Las consultas propias de los comandos usan parámetros.
- **Datos inválidos en todos los formularios (cierre)**: 1.104 peticiones con valores manipulados:
  - vacíos, letras, negativos, números gigantes, `NaN`;
  - dígitos árabes, `<script>`, inyección SQL, fechas imposibles y textos de 5.000 caracteres;
  - como administrador, como usuario normal y sin sesión.

  Solo "mover gallinas de etapa" daba error 500, con un id de grupo no numérico; se corrigió. Tras la corrección:
  0 errores.
- **Cuentas de prueba**: las contraseñas que se compartieron durante el trabajo ya no sirven:
  - se sustituyeron en la copia del servidor de pruebas, y las nuevas quedan solo en un archivo local fuera del
    repositorio;
  - en las demás copias de prueba se inutilizaron.

  Esas cuentas nunca existieron en la base principal.
- **Manipulación de formularios**: se encontraron y corrigieron campos que no se validaban:
  - tipo de alimento;
  - categoría de gasto;
  - longitudes de texto;
  - números gigantes;
  - dígitos no ASCII.

---

## 2. Pendiente (requiere decisión)

### 2.3 Roles más finos
Grupos de Django: "Encargado" (registra y edita) y "Consulta" (solo ve). Más adelante, si el equipo lo pide.

### 3.1 Sacar las bases de datos de Git
- **Hallazgo:** Git rastrea `db.sqlite3` y `db_respaldo.sqlite3`. Contienen usuarios con contraseñas cifradas,
  correos, clientes y ventas.
- `.env` nunca se subió a ninguna rama.
- `.gitignore` ya impide agregar bases nuevas.
- En la rama `entrega-main` ya no se rastrean. Cómo cambiar a esa rama sin perder la base local:
  INSTRUCCIONES_COMPANEROS.md.

---

## 3. Exposición histórica (contraseñas y clave antigua)

Lo que quedó en el historial de Git:
- la SECRET_KEY escrita en `core/settings.py` (commits `885014f` a `3bb30cc`, hasta octubre);
- las bases de datos, con las contraseñas **cifradas** de los usuarios y sus correos.

**Todo lo que se publicó se trata como potencialmente comprometido** (decisión T3), aunque no haya evidencia de un
uso indebido.

Plan recomendado, en orden:

| # | Quién | Acción |
|---|---|---|
| 1 | Johan (dueño del repositorio) | En GitHub → Settings → General, ver si es público. Si lo es y no necesita serlo, cambiarlo a **Private** (Danger Zone → Change visibility) |
| 2 | Johan | En Settings → Collaborators, dejar solo a los integrantes del equipo |
| 3 | Cada usuario de la base | Cambiar su contraseña del sistema por una nueva, que no use en ningún otro sitio. Si la usaba en otro servicio, cambiarla también allí |
| 4 | Administrador | Revisar en `/admin/` → Usuarios que no haya cuentas desconocidas ni superusuarios de más |
| 5 | Cada compañero | `python manage.py check` sin `accounts.W001` (clave secreta propia, nunca la publicada) |
| 6 | Quien configure Gmail | La contraseña de aplicación solo en el `.env`. Si alguna vez se compartió por chat o se subió, revocarla en https://myaccount.google.com/apppasswords y crear otra |
| 7 | Todos | Publicar la retirada de las bases (T2) para que no se suban datos nuevos |

Qué hacer **sin reescribir el historial**:
1. **SECRET_KEY**: no usarla nunca más. `python manage.py check` avisa (`accounts.W001`) si alguien la tiene en su
   `.env`; la comparación se hace por huella, sin guardar ni mostrar la clave. El `.env` de este computador ya usa
   otra.
2. **Contraseñas**: Django las guarda cifradas (PBKDF2), pero con el archivo se puede intentar adivinarlas sin
   límite. Si el repositorio es o fue público, cada usuario de esas bases debe cambiar su contraseña.
3. **Datos personales** (nombres y teléfonos de clientes, correos): si el repositorio es público, valorar volverlo
   privado.
4. Reescribir el historial (`git filter-repo`) solo serviría si **todos** vuelven a clonar, y GitHub puede
   conservar copias. Por eso se recomienda lo anterior y no reescribir. Si el equipo aun así lo decide, es una
   operación aparte, con autorización expresa y respaldo completo del repositorio.

---

## 4. Cómo revertir

- **Cualquier etapa**: `git revert <commit>` crea un commit nuevo y no reescribe el historial. También se puede
  volver a una etiqueta: `respaldo-antes-etapa4`, `respaldo-antes-etapa6`.
- **`DEBUG`**: poner `DEBUG=True` en el `.env`, o cambiar el valor por defecto en `core/settings.py`.
- **Límite de recuperación**: quitar el método `form_valid` de `password_reset_view` en `accounts/views.py`.
- **Transacciones de SQLite**: quitar `'OPTIONS'` de `DATABASES`. Volverían los errores 500 con escrituras
  simultáneas.

Ninguna medida modificó la base de datos: no hay migraciones nuevas.
