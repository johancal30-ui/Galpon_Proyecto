# Galpón Proyecto 🐔

Sistema web (Django) para administrar un galpón de gallinas ponedoras:
- producción por tipo de cubeta;
- ventas, clientes y pagos;
- alimento, consumo e inventario;
- mortalidad y vacunación;
- gastos, rentabilidad y reporte anual en Excel.

## Equipo y módulos

Autoría según los comentarios del código (`Galpon_Proyecto/urls.py`, `models.py`) y el historial de Git:

| Integrante | Rama | Módulos |
|---|---|---|
| Johan | `Johan` | Producción, tipos de cubeta y precios, clientes y abonos, reporte Excel |
| Andrés | `Gato` | Ventas, alimento, gastos operativos, inicio de sesión, etapas de las gallinas |
| Jeffry | `Jeffry` | Mortalidad, vacunación, reporte de rentabilidad, clasificación de huevos |
| Jhon | `Jhon` | Consumo, inventario y alertas de stock |

La rama `entrega-main` reúne el trabajo de todos más las mejoras de la integración. Qué cambió y cómo incorporarlo a otra rama: [CAMBIOS_RAMA_ENTREGA.md](CAMBIOS_RAMA_ENTREGA.md) e [INSTRUCCIONES_COMPANEROS.md](INSTRUCCIONES_COMPANEROS.md).

## Inicio rápido (Windows)

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # y completar SECRET_KEY y DEBUG=True (ver el manual de instalación)
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Abrir http://127.0.0.1:8000/.

## Documentación

| Documento | Para quién | Contenido |
|---|---|---|
| [MANUAL_DE_INSTALACION.md](MANUAL_DE_INSTALACION.md) | Quien instala | Requisitos, `.env`, Gmail, producción, respaldos, errores frecuentes |
| [MANUAL_DE_USUARIO.md](MANUAL_DE_USUARIO.md) | Quien usa el sistema | Cada módulo, formato de números, permisos |
| [MANUAL_DE_ADMINISTRADOR.md](MANUAL_DE_ADMINISTRADOR.md) | Administrador | Aprobar cuentas, bloqueos, SECRET_KEY, respaldos, revisión de datos |
| [PROPUESTA_SEGURIDAD.md](PROPUESTA_SEGURIDAD.md) | Equipo | Medidas de seguridad y su estado |
| [CAMBIOS_RAMA_ENTREGA.md](CAMBIOS_RAMA_ENTREGA.md) | Equipo / docente | Mejoras y correcciones de la integración, por módulo |
| [INSTRUCCIONES_COMPANEROS.md](INSTRUCCIONES_COMPANEROS.md) | Cada integrante | Descargar esta rama, prepararla e incorporar mejoras a su propia rama |

## Pruebas

```powershell
python manage.py check
python manage.py test        # 135 pruebas
```

## Estructura

```
core/                  configuración (settings.py lee todo lo sensible del .env)
accounts/              inicio de sesión, registro, recuperación de contraseña, seguridad
Galpon_Proyecto/       módulos del galpón (modelos, vistas, plantillas, reportes, comandos)
  management/commands/ conciliar_datos, importar_registros_johan, correos_usuarios
```

## Reglas del repositorio

- Nunca subir `.env` ni bases de datos (`*.sqlite3` está en `.gitignore`).
- Hacer un respaldo de la base antes de migrar o corregir datos.
