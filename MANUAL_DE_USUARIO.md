# Manual de usuario — Galpón Proyecto

Sistema para llevar la producción, las ventas y los gastos de un galpón de gallinas ponedoras.

## 1. Entrar y salir

- **Crear una cuenta**: en la pantalla de inicio, "Regístrate". Pide usuario, correo y contraseña. La cuenta
  queda **esperando la aprobación del administrador**: hasta entonces aparece "Tu cuenta aún no ha sido aprobada".
- **Iniciar sesión**: usuario y contraseña. Después de **5 intentos fallidos** el acceso se bloquea 15 minutos.
- **Cerrar sesión**: botón "Cerrar sesión", arriba a la derecha.
- **Cierre automático**: tras **15 minutos sin usar el sistema** la sesión se cierra sola. Lo que no se haya
  guardado se pierde: guarda antes de dejar el computador.
- **¿Olvidaste la contraseña?** En la pantalla de inicio, escribe tu correo. Llega un enlace que:
  - sirve **una sola vez**;
  - vence a los **3 días**.

  Por seguridad, la pantalla dice lo mismo exista o no el correo. Como máximo se envían 3 correos por hora a la
  misma dirección.

## 2. Cómo escribir los números

| Escribes | El sistema entiende |
|---|---|
| `1500` o `1.500` | mil quinientos |
| `85.000` | ochenta y cinco mil |
| `40,5` | cuarenta y medio (la coma es el decimal) |
| `85.000,50` | ochenta y cinco mil con cincuenta centavos |

- En cantidades de huevos o de gallinas solo se aceptan enteros.
- Las fechas futuras no se aceptan.

## 3. Módulos (pantalla de inicio)

| Módulo | Para qué sirve | Notas |
|---|---|---|
| **Producción** | Huevos del día por tipo de cubeta (A, AA, AAA, Jumbo) y los rotos | Las cubetas (30 huevos) y los sobrantes se calculan solos; los sobrantes pasan al día siguiente. "Generar suma" totaliza un rango de fechas |
| **Ventas** | Registrar una venta: cliente, tipo de cubeta, cantidad, precio y lo que pagó en el momento | No deja vender más cubetas de las que hay de ese tipo. El precio sale de la página de Precios, pero se puede cambiar. Filtro por clasificación |
| **Clientes** | Lista con lo comprado, lo pagado y lo que debe. Dentro de cada cliente: sus compras, sus pagos y **registrar un abono** | Un abono no puede superar la deuda. Búsqueda por nombre o teléfono; consulta por fechas |
| **Precios** | Precio de lista de cada tipo de cubeta | |
| **Alimento** | Compras de bultos: tipo, cantidad, kilos por bulto, costo y proveedor | Muestra el stock por tipo y el total invertido entre dos fechas |
| **Consumo** | Bultos gastados al día y gallinas alimentadas | Al guardar muestra los gramos por gallina al día y el stock restante. Si el consumo queda fuera de 80 a 130 g por gallina al día, avisa con ⚠️ (se guarda igual: revisa si hubo un error al escribir). No deja consumir más bultos de los que hay ni alimentar más gallinas de las que hay en la etapa |
| **Inventario** | Gallinas vivas por etapa, registrar grupos de gallinas, moverlas de etapa y existencias de insumos | Mover una parte de un grupo crea un grupo nuevo; el total no cambia |
| **Mortalidad** | Aves muertas por lote, con la causa | No deja registrar más muertes que aves vivas |
| **Vacunación** | Vacunas aplicadas por lote y refuerzos | Avisa si la cobertura es parcial y calcula la fecha del refuerzo |
| **Gastos** | Gastos del galpón (servicios, transporte, mano de obra...) | Muestra el gasto del mes y el costo por cubeta (gastos + alimento) |
| **Reportes** | Rentabilidad entre dos fechas: ventas menos gastos y alimento | |
| **Descargar reporte Excel** | Reporte anual: ventas, gastos (con alimento), utilidad, bultos y huevos por mes, más hojas de detalle | En el Excel solo se modifican las celdas blancas |

Las listas largas se muestran por páginas (5 o 20 registros por página, según el módulo).

## 4. Editar y eliminar

- **Todos** los usuarios pueden registrar, consultar y **editar**.
- Solo el **administrador** puede **eliminar**: los demás no ven el botón 🗑️ y, si lo intentan por otra vía, el
  sistema lo rechaza.
- Al eliminar una venta también se elimina el pago que se registró con ella. La pantalla de confirmación lo
  muestra antes.
- No se puede eliminar ni reducir una producción si ya se vendieron las cubetas que dependen de ella.

## 5. Problemas comunes

| Mensaje | Qué hacer |
|---|---|
| "Stock insuficiente de cubetas …" | Revisa la producción registrada de ese tipo o elige otro tipo |
| "El abono supera lo que debe el cliente" | Revisa el monto; el cliente no debe tanto |
| "Solo un administrador puede eliminar registros" | Pídeselo al administrador |
| "Demasiados intentos fallidos" | Espera 15 minutos o recupera la contraseña |
| La página vuelve al inicio de sesión | Pasaron 15 minutos sin actividad; vuelve a entrar |
