# Selección de personal

Aplicación web para la red local. Un equipo hace de servidor y guarda los datos; cada usuario entra con su navegador, sin instalar nada.

## Instalar en el equipo servidor (Windows)

Lo normal es usar `Instalar-Talento-Humano.exe`, que trae Python y las librerías, no necesita internet y deja accesos en el menú Inicio. Los pasos están en el manual de instalación. Para instalar solo con el código:

1. Instala Python 3.11 o posterior desde python.org, con la opción «py launcher».
2. Copia esta carpeta a un lugar fijo, por ejemplo `C:\TalentoHumano`. Solo la persona que administra el equipo debería tener acceso a ella.
3. Abre `instalar.bat`. Necesita internet esta única vez. Anota las cinco claves temporales que muestra al final.
4. Abre `iniciar.bat` y deja la ventana abierta. En ese equipo abre `abrir.bat` o entra a `http://127.0.0.1:8080`.

Hasta aquí solo se puede entrar desde el propio servidor.

## Abrir la aplicación a los demás equipos

1. Cierra la aplicación. Abre `activar-red.bat` y acepta el permiso de administrador. Crea el certificado, y abre los puertos 8080 y 8081 solo a la red local y solo si la red de Windows está marcada como «Privada» o de dominio.
2. Abre `iniciar.bat`. La ventana muestra las direcciones, por ejemplo `https://SERVIDOR:8080`. Usa la del nombre: sigue sirviendo si cambia la dirección IP.
3. En «Administración», «Dispositivos», aparece un código QR. Ábrelo desde cada celular, tableta o computador conectado a la misma red. La guía lleva por tres pasos: descargar el certificado, activarlo e instalar la aplicación con su icono.

El paso del certificado es manual y se hace una vez por dispositivo: los navegadores lo exigen para instalar una aplicación de un servidor propio. Si la empresa tiene un dominio de internet, el área de sistemas puede evitarlo con un certificado público: guarda `servidor.crt` y `servidor.key` en `datos\certificado` y borra `instalar-en-los-equipos.crt`.

Pide a quien administra la red que deje fija la dirección IP del servidor. La mayoría de los celulares entran por esa dirección, y si cambia hay que crear otro certificado.

No copies ningún otro archivo de la carpeta `certificado`. El certificado vence a los 800 días o si cambia el nombre del servidor: repite los tres pasos.

Para que arranque al iniciar sesión: `Win + R`, escribe `shell:startup` y pega allí un acceso directo a `iniciar.bat`. Configura el equipo para que no se suspenda.

## Acceso desde otra sede por VPN

La aplicación admite la VPN NetBird en una entrada aparte, el puerto 8443, que solo acepta direcciones de esa VPN. La red local sigue igual.

1. Instala NetBird en el servidor, inicia sesión y comprueba que diga «Connected».
2. En la consola de NetBird borra la regla «Default», que permite todo, y crea una que deje al grupo del Gerente llegar al servidor solo por TCP 8443. NetBird abre el firewall de Windows a toda su red: lo que limita el acceso es esa regla.
3. Abre `activar-vpn.bat` y acepta el permiso de administrador. Muestra la dirección para el Gerente. Después cierra la aplicación y abre `iniciar.bat`.
4. Entrega al Gerente el archivo `datos\certificado\instalar-para-la-vpn.crt`, que debe instalar una vez en «Entidades de certificación raíz de confianza».

Para quitarlo, borra `datos\certificado\vpn.json`, la regla «Seleccion de personal VPN» del firewall y desinstala NetBird.

## Permisos

| Acción | Coordinador | Gerente | Analistas | Administrador | Superadministrador |
| --- | --- | --- | --- | --- | --- |
| Consultar vacantes, candidatos y compromisos | Sí | Sí, sin verlos en el menú | Sí | No | No |
| Crear, editar e importar vacantes | Sí | No | No | No | No |
| Autorizar prórrogas de compromisos, con su usuario y clave | Sí | No | No | No | No |
| Solicitar prórrogas y elegir la analista responsable | Sí | Sí | Sí | No | No |
| Crear y editar candidatos y compromisos, importar sus Excel, subir archivos | No | Sí | Sí | No | No |
| Descargar listas en Excel | Sí | No | Sí | No | No |
| Indicadores e informes gerenciales | Sí | Sí | No | No | No |
| Informe operativo | Consulta | Sí | Sí | No | No |
| Retirar archivos de un expediente | No | Sí | No | No | No |
| Crear, modificar y eliminar cuentas de Coordinador, Gerente y Analistas; ver dispositivos | Sí | No | No | Sí | Sí |
| Cuentas de administración, clave de los PDF, correos, rutinas, copias y auditoría | No | No | No | No | Sí |


«Coordinador» es el Coordinador de Recursos Humanos, antes Jefe de Talento; en el código su rol se llama `jefe`. «Gerente» es el Gerente de Talento Humano; su rol se llama `director`. Los permisos se cambian en `PERMISOS`, en `web/base.py`. Cada cuenta necesita un correo institucional: quien no lo tenga lo escribe la próxima vez que entre, y después solo se cambia en Administración.

## Plazo de los compromisos

Un compromiso es un documento vencido, pendiente o por revisar. Tiene un mes calendario desde que aparece. Los que ya existían al instalar esta versión cuentan desde ese día.

- La aplicación alerta cuando faltan 15 días, cuando faltan 8 y el día del plazo. «Compromisos» muestra la cuenta regresiva hasta el próximo.
- El último día todavía se puede modificar. Desde el siguiente queda bloqueado: no admite cambios, archivos ni datos del Excel.
- Solo el Coordinador autoriza más plazo, con su usuario y clave, para una persona o para toda la lista filtrada. Queda en la auditoría con el motivo.
- Marcarlo cumplido y devolverlo a pendiente antes de un mes conserva el plazo anterior.
- «Avisar por WhatsApp» abre WhatsApp con el mensaje escrito y lo envía una persona. No se automatiza porque WhatsApp puede bloquear el número.

## Avisos por correo desde Outlook

La rutina «Revisar plazos de compromisos» corre cada día a las 6:00 a. m., con la aplicación abierta. Cada aviso sale del correo de la analista responsable, y les llega a ella y al Coordinador. Si una persona no tiene responsable, les llega a las dos analistas. Si falla, se reintenta cada 30 minutos durante tres días.

Microsoft está retirando el envío con usuario y clave desde aplicaciones, así que se usa Microsoft Graph. Pide esto al área que administra Microsoft 365:

1. Registrar una aplicación de un solo inquilino en Microsoft Entra, sin URI de redirección, y crear un secreto de cliente.
2. No darle el permiso `Mail.Send` en Entra, porque valdría para todos los buzones. En Exchange Online, crear un grupo de seguridad con correo que tenga solo los buzones de las dos analistas y autorizar la aplicación para ese grupo:

   ```powershell
   Connect-ExchangeOnline
   New-ServicePrincipal -AppId <Id. de aplicación> -ObjectId <Id. de objeto, en Aplicaciones empresariales> -DisplayName "Avisos Talento Humano"
   New-ManagementScope -Name "Analistas TH" -RecipientRestrictionFilter "MemberOfGroup -eq '<DistinguishedName del grupo>'"
   New-ManagementRoleAssignment -App <Id. de aplicación> -Role "Application Mail.Send" -CustomResourceScope "Analistas TH"
   Test-ServicePrincipalAuthorization -Identity <Id. de aplicación> -Resource <correo de una analista>
   ```

3. Permitir que el servidor salga a `login.microsoftonline.com` y `graph.microsoft.com` por el puerto 443.
4. Entregar al Superadministrador de la aplicación, por un medio seguro, el Id. de directorio, el Id. de aplicación, el secreto y su fecha de caducidad.

El permiso puede tardar hasta dos horas en funcionar. El Superadministrador escribe los datos en Administración > Avisos y envía una prueba. Quedan en `datos/correo.json`, que no entra en las copias de respaldo. Mientras tanto, las alertas se ven en la aplicación.

## Logo y bienvenida

El logo está en `static/logo.svg`; `static/logo-corto.svg` es la versión corta del menú y de los iconos. Gira al abrir y al tocarlo, salvo en los dispositivos configurados para reducir el movimiento. La pantalla de bienvenida sale solo la primera vez en cada navegador.

## Celulares y tabletas

Las pantallas se adaptan al tamaño del dispositivo: el menú se abre con el botón de las tres líneas y las tablas se ven como tarjetas. La aplicación instalada necesita estar en la red de la empresa y no guarda datos de las personas en el dispositivo.

## Atajos

- **Candidatos:** elige perfilamiento, asistencia o resultado en la misma tabla y se guarda solo. Un motivo aparece cuando hace falta.
- **Expediente:** cambia el estado o la fecha de un documento en la lista y se guarda solo.
- **Candidatos por hacer:** el filtro de la lista muestra las entrevistas de hoy y a quién le falta asistencia o resultado. Quien no asiste no continúa en la selección.
- **Buscador:** está arriba en todas las páginas; la tecla `/` lleva a él. Busca por nombre, documento, contacto o cargo.
- **Vacante:** «Cubrir vacante» y «Registrar retiro» piden solo los datos necesarios.
- **Candidato seleccionado:** «Crear expediente» pasa sus datos a Compromisos.

## Importar los Excel

En «Importar», elige los tres archivos a la vez. La aplicación reconoce cuál es cada uno:

- **Requisiciones:** la hoja «Base de Datos» del informe de selección. Los indicadores se recalculan en la aplicación.
- **Entrevistas:** cada hoja es un cargo. Las celdas combinadas valen para todas sus filas.
- **Control documental:** la hoja «CONTROL GD». Las hojas y columnas ocultas no se importan.

Antes de guardar muestra lo nuevo, lo que cambia y los datos dudosos. Los Excel originales no se modifican.

Puedes volver a importar un archivo actualizado: solo se aplica lo que cambió en el Excel. Si el mismo dato también se editó en la aplicación, se conserva el de la aplicación y se avisa. Nada se borra al importar.

## Cómo se calcula

- **Oportunidad:** vacantes cubiertas en 20 días hábiles o menos, sobre las cubiertas, por mes de apertura. Los festivos de Colombia se calculan solos.
- **Cumplimiento:** vacantes cubiertas sobre las solicitadas, por mes de apertura.
- **Rotación temprana:** retiros a los 60 días o menos del ingreso, sobre los ingresos del mes.
- **Compromisos (documentos):** un «OK» con vencimiento pasado aparece como «Vencido», y «Por vencer» si faltan 60 días o menos. «Fecha curso» y «Fecha póliza» se leen como fechas de vencimiento.

## Informes gerenciales

En «Informes», el Gerente y el Coordinador eligen el tipo, el periodo, el cargo y a quién va dirigido. Hay ocho tipos: ejecutivo, oportunidad, cumplimiento, rotación, candidatos, comparativo anual, vacantes vigentes y compromisos. «Crear otro igual» abre la plantilla con los mismos datos. Cada informe guarda las cifras del momento en que se crea.

«Descargar PDF protegido» entrega un archivo cifrado que se abre e imprime sin clave. Copiar, editar o extraer texto pide la clave de protección, que el Superadministrador fija en «Administración». Esa clave queda solo en `datos\clave-pdf`, no se incluye en las copias de respaldo y vale para los PDF que se descarguen después.

Es una protección disuasiva: los lectores habituales la respetan, pero hay programas que la ignoran, y nada impide una captura de pantalla. No envíes un informe a quien no deba ver su contenido.

## Módulo de administración

Entran el Superadministrador, el Administrador y el Coordinador, que cambia de módulo desde el menú. Los dos primeros no ven candidatos, expedientes ni informes. El Superadministrador ve además la última copia de respaldo, las rutinas y la actividad reciente. «Hacer copia ahora» guarda un respaldo en la carpeta `respaldos`.

## Rutinas

El Superadministrador puede programar informes y copias de respaldo diarias, semanales o mensuales. Corren a las 6:00 a. m. mientras la aplicación está abierta; si estaba cerrada, corren al abrirla. Las copias quedan en la carpeta `respaldos`.

## Pasar los datos a otro servidor

1. En el equipo actual, cierra la aplicación y abre `llevar-datos.bat`. Crea un archivo cifrado en la carpeta `traslado`, muestra su clave una sola vez y deja la aplicación cerrada en ese equipo.
2. En el servidor nuevo, recién instalado, abre `recibir-datos.bat`, arrastra el archivo y escribe la clave. Compara las cantidades que muestran los dos equipos.

Pasan las cuentas con sus claves, los datos, los plazos, los archivos, la clave de los PDF y la conexión de correo. Los certificados no: en el servidor nuevo abre `activar-red.bat`. Si el traslado se cancela, borra `datos\trasladado.txt` en el equipo anterior.

## Respaldos

`respaldo.bat E:\Respaldos` guarda base y archivos en un zip, incluso con la aplicación en uso. El Superadministrador también puede programarlo en «Rutinas». Guarda la copia en otro equipo o disco. Contiene datos personales.

Para restaurar: cierra la aplicación, renombra la carpeta `datos`, crea una nueva y extrae el zip dentro.

## Actualizar la aplicación

1. Ejecuta `respaldo.bat` y cierra la ventana de la aplicación.
2. Extrae la versión nueva y copia su contenido sobre la carpeta actual, aceptando reemplazar. El paquete no trae `datos`, `entorno` ni `respaldos`, así que esas carpetas se conservan con tus registros y claves.
3. Ejecuta `instalar.bat`: agrega las librerías nuevas y conserva las cuentas y los datos. Si la versión trae una cuenta nueva, muestra su clave temporal. Después abre `iniciar.bat`. Al pasar de una versión sin cifrado, ejecuta `activar-red.bat` para que entren los demás equipos.

## Prueba de correo con Google

En Administración > Avisos, el Superadministrador puede enviar un correo de prueba desde una cuenta de Google de una analista. Pide una contraseña de aplicación, que se crea en https://myaccount.google.com/apppasswords con la verificación en dos pasos activa. Se usa una vez y no se guarda. Sale un solo correo, a una sola dirección, con nombres abreviados, y no marca avisos como enviados. Los avisos diarios siguen saliendo solo por Outlook.

## Usuarios

En Administración > Usuarios, el Administrador y el Coordinador crean, modifican y eliminan las cuentas de Coordinador, Gerente y Analistas. El Superadministrador maneja además las de administración. La cuenta `administrador` de versiones anteriores pasa a Superadministrador con la misma clave. Una cuenta nueva recibe una clave temporal que se muestra una sola vez. Para eliminar, la aplicación pide la clave de quien elimina y, si la cuenta es de una analista con personas a cargo, quién sigue con ellas. El historial y los archivos que subió se conservan. Nadie puede eliminar su propia cuenta, así que siempre queda un Superadministrador.

## Si algo falla

- **Se perdió la clave del Superadministrador:** en el servidor, abre `clave-nueva.bat`. Desde esa cuenta se generan las claves temporales de los demás.
- **El puerto 8080 está ocupado:** ejecuta `set PUERTO=8090` antes de `iniciar.bat`, desde la misma consola. En `activar-red.bat` cambia también el 8080.

## Seguridad

- **Conexión:** sin certificado, la aplicación solo atiende al propio servidor. A la red atiende únicamente con cifrado. El puerto 8081 no va cifrado: solo entrega la guía de instalación y el certificado, sin acceso a los datos. Rechaza direcciones que no sean de la red local. No publiques el puerto en internet.
- **Acceso:** cinco intentos fallidos bloquean la cuenta 10 minutos, y veinte bloquean el equipo desde el que se intenta. La sesión se cierra tras 60 minutos sin uso o 10 horas en total. «Salir» la cierra en todos los navegadores de esa cuenta.
- **Archivos:** se comprueba que el contenido corresponda al formato y siempre se descargan, nunca se abren dentro de la aplicación.
- **Datos guardados:** la carpeta `datos` y las copias no están cifradas. Limita quién entra al equipo servidor y activa BitLocker si Windows lo ofrece.

## Organización del código

`app.py` tiene las órdenes de consola. En `web/`, cada archivo es una parte: `base` (roles, permisos y base de datos), `acceso`, `consultas`, `fichas`, `archivos`, `importacion`, `informes`, `plantillas` (tipos de informe), `pdf`, `administracion`, `traslado`, `servidor`, `instalador` y `formato`. `lectura.py` lee los Excel y `calculos.py` tiene las reglas de los indicadores.

## Pruebas

`pip install pytest pypdf` y `python -m pytest`.
