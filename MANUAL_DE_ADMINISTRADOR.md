# Manual del administrador — Galpón Proyecto

**Administrador** es una cuenta con `is_superuser` activado. Puede hacer todo lo que hace un usuario, y además:
- eliminar registros;
- aprobar cuentas;
- entrar al panel `/admin/`.

## 1. Primer administrador

```powershell
python manage.py createsuperuser
```

## 2. Aprobar cuentas nuevas

1. Las cuentas creadas desde "Regístrate" quedan inactivas. En la pantalla de inicio, el administrador ve un aviso
   con el número de cuentas pendientes y un enlace.
2. En el panel: **Usuarios** → abrir la cuenta → marcar **Activo** → Guardar.
3. Para dar permisos de administrador a otra persona, marcar **Estado de superusuario**. Hazlo solo con
   personas de confianza: podrán borrar datos.

Las cuentas que ya existían antes de la etapa 4 no cambiaron.

## 3. Bloqueo por intentos fallidos

- 5 fallos con el mismo usuario desde el mismo computador, o 20 fallos desde un mismo computador con cualquier
  usuario, bloquean el acceso **15 minutos**. Pasado ese tiempo se desbloquea solo.
- Para desbloquear antes:
  - en desarrollo, reinicia el servidor (los contadores están en memoria);
  - en producción, con el servidor cerrado, borra la carpeta `.cache_galpon` (solo contiene contadores) y vuelve
    a abrirlo.
- Si alguien no recuerda su contraseña, que use "¿Olvidaste tu contraseña?". También puedes cambiársela desde
  `/admin/` → Usuarios → "Cambiar contraseña". No la envíes por chat: que la cambie al entrar.

## 4. Recuperación de contraseña

- Funciona solo para cuentas **activas** que tengan correo. Para completar el correo de las cuentas antiguas
  (decisión T9), pide a cada persona su dirección; **nunca la inventes**:
  ```powershell
  python manage.py correos_usuarios                                         # lista las cuentas sin correo
  python manage.py correos_usuarios --usuario NOMBRE --correo DIRECCION      # simula
  python manage.py correos_usuarios --usuario NOMBRE --correo DIRECCION --aplicar
  ```
  Solo cambia el correo (no permisos ni contraseñas) y rechaza un formato inválido o un correo que ya tenga otra
  cuenta. También se puede hacer desde `/admin/` → Usuarios.
- Envío real por Gmail: MANUAL_DE_INSTALACION.md, sección 7. **El envío real todavía no se ha probado con la
  cuenta del galpón**: solo con un servidor simulado. Haz la prueba con `sendtestemail` en cuanto esté la
  contraseña de aplicación.
- Si Gmail falla, el usuario ve la misma pantalla de "enviado" y el error aparece en la terminal del servidor
  (`django.contrib.auth`).

## 5. Cambiar la SECRET_KEY

Hazlo si `python manage.py check` muestra `accounts.W001`, o si la clave se pudo haber expuesto.
1. Genera una nueva (MANUAL_DE_INSTALACION.md, sección 3).
2. En el `.env`: pon la nueva en `SECRET_KEY` y la anterior en `SECRET_KEY_FALLBACKS`. Así las sesiones abiertas
   siguen funcionando.
3. Reinicia el servidor. Unos días después, borra la línea `SECRET_KEY_FALLBACKS` y reinicia otra vez.

Cambiarla no afecta a las contraseñas. Sí invalida los enlaces de recuperación pendientes cuando se quita la
clave anterior.

## 6. Respaldos

- Haz una copia de `db.sqlite3` **con el servidor cerrado**, fuera de la carpeta del proyecto, por ejemplo cada
  semana y siempre antes de actualizar.
- Guarda la huella: `Get-FileHash db.sqlite3 -Algorithm SHA256`.
- Para restaurar: MANUAL_DE_INSTALACION.md, sección 9.

## 7. Revisar la calidad de los datos

```powershell
python manage.py conciliar_datos
```
Es solo lectura y no cambia nada. Revisa:
- integridad de la base;
- duplicados exactos y posibles;
- stock negativo;
- clientes con saldo a favor;
- kilos por bulto raros;
- fechas muy antiguas o futuras;
- totales guardados;
- gastos que parecen compras de alimento.

Revisa cada aviso con el equipo. No borres nada solo porque aparezca un aviso.

## 8. Corregir datos

Corrige los registros desde las pantallas, con un usuario administrador: pasan por las mismas validaciones.
Antes de cualquier corrección masiva, haz un respaldo de la base (sección 6).

## 9. Qué vigilar

| Qué | Dónde |
|---|---|
| Cuentas pendientes de aprobar | Aviso en la pantalla de inicio |
| Errores de correo | Terminal del servidor; `python manage.py check` (avisos W003 y W004) |
| Avisos de seguridad | `python manage.py check` y, en el servidor, `check --deploy` |
| Dependencias con vulnerabilidades | `pip-audit -r requirements.txt` (herramienta gratuita, opcional) |
| Stock negativo, saldos raros | `python manage.py conciliar_datos` |
