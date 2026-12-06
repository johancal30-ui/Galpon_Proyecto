# Instrucciones para el equipo: usar la rama `entrega-main`

`entrega-main` es una rama independiente con todo el trabajo integrado y mejorado. Tu rama y `main` no cambian.
Puedes:
- (A) solo revisarla;
- (B) trabajar sobre ella;
- (C) llevar a tu rama todo o parte de su código.

Qué trae: [CAMBIOS_RAMA_ENTREGA.md](CAMBIOS_RAMA_ENTREGA.md).

> ⚠️ **Importante.** En `entrega-main` las bases de datos (`db.sqlite3`, `db_respaldo.sqlite3`) **ya no están en
> Git**. Si cambias de tu rama a `entrega-main`, Git **borra** tu `db.sqlite3` de la carpeta. Haz siempre el
> paso 1 antes, y guarda o confirma tus cambios locales.

Todos los comandos son para PowerShell, desde la carpeta del proyecto.

## 1. Antes de nada: respaldar tu base y tus cambios

Con el servidor cerrado (`Ctrl + C`):
```powershell
New-Item -ItemType Directory -Force C:\Respaldo_Galpon
$f = Get-Date -Format "yyyyMMdd_HHmmss"
Copy-Item db.sqlite3 "C:\Respaldo_Galpon\db_$f.sqlite3"
if (Test-Path db_respaldo.sqlite3) { Copy-Item db_respaldo.sqlite3 "C:\Respaldo_Galpon\db_respaldo_$f.sqlite3" }
if (Test-Path .env) { Copy-Item .env "C:\Respaldo_Galpon\env_$f.txt" }
Get-FileHash db.sqlite3, "C:\Respaldo_Galpon\db_$f.sqlite3" -Algorithm SHA256
```
- Las dos huellas deben ser **iguales**. La carpeta `C:\Respaldo_Galpon` queda fuera del proyecto, a propósito.
- Guarda tus cambios de código sin terminar en tu rama:
  ```powershell
  git status
  git add -A
  git commit -m "Mis cambios antes de revisar entrega-main"
  ```
  Si `git status` muestra `db.sqlite3` modificada, no hace falta incluirla en el commit: ya está en tu respaldo.

## 2. Descargar la rama

```powershell
git fetch origin
git branch -r          # debe aparecer origin/entrega-main
```
También se ve en GitHub, en el selector de ramas, como `entrega-main`.

### (A) Solo revisarla, sin cambiar de rama

```powershell
git log --oneline -1 origin/entrega-main
git diff --stat HEAD origin/entrega-main            # qué archivos cambian respecto a tu rama
git diff HEAD origin/entrega-main -- Galpon_Proyecto/views.py
```

### (B) Trabajar sobre ella en una carpeta aparte (lo más seguro)

Tu carpeta actual y tu base quedan intactas:
```powershell
git worktree add ..\Galpon_entrega origin/entrega-main -b mi-rama-entrega
cd ..\Galpon_entrega
```
Luego sigue el paso 3 en esa carpeta.

### (B') Trabajar sobre ella en la misma carpeta

Solo después del paso 1:
```powershell
git switch -c mi-rama-entrega origin/entrega-main      # Git borra db.sqlite3 de la carpeta: es lo esperado
Copy-Item "C:\Respaldo_Galpon\db_<fecha>.sqlite3" db.sqlite3
git status                                              # db.sqlite3 ya no aparece: Git la ignora
```
**Antes de volver a tu rama antigua** (`git switch Gato`, por ejemplo), saca `db.sqlite3` de la carpeta o Git se
negará a cambiar. Después vuelve a copiarla.

## 3. Preparar y ejecutar

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
- Si no tienes `.env`, cópialo de `.env.example`.
- En el `.env`: `DEBUG=True` y una `SECRET_KEY` **propia y nueva**, generada con:
  ```powershell
  python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
  ```

```powershell
python manage.py check            # no debe aparecer accounts.W001
python manage.py migrate          # aplica las migraciones nuevas a tu base (ya respaldada)
python manage.py test             # 135 pruebas
python manage.py runserver        # http://127.0.0.1:8000/
```
Si no tienes base (carpeta nueva), `migrate` crea una vacía. Crea un administrador con
`python manage.py createsuperuser`.

## 4. Crear tu propia rama de trabajo a partir de `entrega-main`

```powershell
git switch -c <tu-nombre>-mejoras origin/entrega-main
# ... trabajas, pruebas ...
git add -A
git commit -m "Describe tu cambio"
git push -u origin <tu-nombre>-mejoras
```
- Nunca subas `.env` ni bases de datos: `.gitignore` ya lo impide.
- Nunca uses `git push --force`.

## 5. (C) Llevar mejoras a tu rama actual

`entrega-main` se publicó como **un solo commit**, para no volver a subir datos reales del historial. Por eso no se
pueden elegir commits sueltos. Se incorpora por archivos o completa.

**Todo el código:**
```powershell
git switch <tu-rama>
git merge origin/entrega-main
```
Si hay conflictos, Git los marca:
1. Abre cada archivo marcado, quédate con lo que corresponda y guarda.
2. `git add <archivo>`.
3. `git commit`.

**Solo algunos archivos** (por ejemplo, la validación de mortalidad o la paginación):
```powershell
git switch <tu-rama>
git diff HEAD origin/entrega-main -- Galpon_Proyecto/forms.py            # mira primero qué cambia
git checkout origin/entrega-main -- Galpon_Proyecto/forms.py              # trae el archivo completo
git commit -m "Incorpora forms.py de entrega-main"
```
- Si un archivo nuevo depende de otros (por ejemplo `views.py` de `stock_huevos.py` y de las migraciones),
  tráelos juntos.
- Después: `python manage.py migrate` y `python manage.py test`.
- Para traer solo una parte de un archivo: `git checkout -p origin/entrega-main -- <archivo>` pregunta bloque
  por bloque.

## 6. Seguridad

- Si usaste la aplicación con alguna de las bases que estaban subidas a GitHub, **cambia tu contraseña**: el
  repositorio es público y esas bases contienen las contraseñas cifradas.
- Agrega tu correo a tu cuenta para poder recuperar la contraseña. El administrador lo registra con
  `python manage.py correos_usuarios`.
