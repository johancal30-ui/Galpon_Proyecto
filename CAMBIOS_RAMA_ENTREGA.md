# Cambios de la rama `entrega-main`

Esta rama reúne el trabajo de todas las ramas (`Gato`, `Johan`, `Jeffry`, `Jhon`), más las mejoras de la
integración. Es una rama **independiente**: no se fusionó con `main` ni modifica las ramas de nadie. Cada
integrante decide qué incorporar a la suya (ver INSTRUCCIONES_COMPANEROS.md).

**No contiene bases de datos, credenciales ni datos de clientes.** Los ejemplos de las pruebas son ficticios.

## Cambios por módulo

| Módulo | Qué cambió | Archivos principales |
|---|---|---|
| **Ventas y stock de cubetas** | Cada venta tiene tipo de cubeta (A, AA, AAA, Jumbo). No deja vender más de lo producido de ese tipo, ni siquiera con dos ventas simultáneas. El precio sale de la página de Precios. Al eliminar una venta se elimina el pago registrado con ella. Filtro por clasificación | `stock_huevos.py`, `views.py`, `models.py`, `venta*.html`, migraciones 0027–0029 y 0031 |
| **Producción** | Huevos por tipo de cubeta; cubetas y sobrantes calculados. No deja reducir ni eliminar una producción si sus cubetas ya se vendieron | `views.py`, `produccion*.html`, `stock_huevos.py` |
| **Clientes y abonos** | Deuda y pagos por cliente; un abono no puede superar la deuda; búsqueda y paginación | `views.py`, `cliente*.html`, `abono_eliminar.html` |
| **Alimento y gastos** | Números con punto de miles y coma decimal (`1.500`, `40,5`). Validación en el servidor: tipos, categorías, longitudes y montos máximos | `numeros.py`, `views.py`, `alimento*.html`, `gasto*.html` |
| **Consumo e inventario** | Gallinas alimentadas por registro; población según la etapa; aviso ⚠️ si el consumo sale de 80 a 130 g por gallina al día; páginas en modo estándar del navegador, con el mismo aspecto | `views.py`, `models.py` (migración 0032), `consumo_form.html`, `inventario.html` |
| **Etapas de las gallinas** | Mover un grupo (o una parte) de etapa, con validación de datos | `views.py`, `inventario.html` |
| **Mortalidad y vacunación** | No deja registrar más muertes que aves vivas (validación restaurada); listas paginadas | `forms.py`, `views.py`, `mortalidad*.html`, `vacunacion*.html` |
| **Rentabilidad y Excel** | Incluye el alimento en los gastos; fechas en hora de Colombia; los textos que empiezan por "=" no se convierten en fórmulas | `reportes.py`, `views.py`, `reporte_rentabilidad.html` |
| **Inicio de sesión y cuentas** | Aprobación de cuentas nuevas por el administrador, límite de intentos, cierre tras 15 minutos de inactividad, cerrar sesión con POST, recuperación de contraseña por Gmail con límite de solicitudes | `accounts/` (`views.py`, `seguridad.py`, `middleware.py`, `forms.py`, plantillas) |
| **Permisos** | Solo el administrador elimina, en el servidor y en los botones | `permisos.py`, `views.py`, plantillas |
| **Configuración** | Todo lo sensible en `.env`; `DEBUG` apagado por defecto; HTTPS y cookies seguras en producción; avisos propios en `python manage.py check` | `core/settings.py`, `accounts/checks.py`, `.env.example` |
| **Accesibilidad** | Botón de accesibilidad (tamaño de letra, contraste, espaciado); etiquetas asociadas a cada campo | `static/accessibility/`, `includes/accessibility.html`, plantillas |
| **Comandos** | `conciliar_datos` (revisión de la base, solo lectura); `importar_registros_johan`; `correos_usuarios` (completar el correo de las cuentas) | `management/commands/` |

El diseño original (gallinas, logo, colores e iconos) se conserva.

## Calidad

- 135 pruebas automáticas (`python manage.py test`), todas aprobadas.
- `python manage.py check` sin problemas.
- Recorrido en el navegador de 24 pantallas en 5 tamaños (PC, portátil, tablet y dos celulares): sin problemas.
- 1.104 envíos de datos inválidos a todos los formularios: ningún error del servidor.
- Dependencias sin vulnerabilidades conocidas (`pip-audit`).

## Cambios que afectan a todos

- **Las bases de datos ya no están en Git** en esta rama: cada uno conserva la suya en su computador. Antes de
  cambiar de rama, respalda la tuya (INSTRUCCIONES_COMPANEROS.md, paso 1).
- **Hay migraciones nuevas** (0027 a 0032): después de incorporar el código, `python manage.py migrate`, con un
  respaldo hecho antes.
- **`DEBUG` vale `False` si no se indica**: pon `DEBUG=True` en tu `.env` para trabajar en tu computador.
- **Las cuentas nuevas necesitan aprobación** del administrador.
