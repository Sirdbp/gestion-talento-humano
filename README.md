# Gestión de talento humano

Aplicación web para la selección de personal y el control documental, pensada para la red local de una empresa. Un equipo con Windows hace de servidor y las demás personas entran con su navegador, desde computador, tableta o celular.

- Vacantes, candidatos y expedientes, con importación desde Excel.
- Compromisos con plazo, alertas, bloqueo al vencer y prórrogas autorizadas.
- Indicadores de oportunidad, cumplimiento y rotación temprana.
- Informes gerenciales en PDF protegido.
- Cinco perfiles con permisos distintos, auditoría y copias de respaldo.
- Conexión cifrada en la red local y entrada opcional por VPN.

Hecha con Python, Flask y SQLite.

## Probarla

Con Python 3.11 o posterior, desde la carpeta `aplicacion`:

```
pip install -r requirements.txt
python app.py preparar
python app.py servir
```

`preparar` crea la base y muestra una sola vez las claves temporales. Después abre `http://127.0.0.1:8080`. En Windows también se puede usar `instalar.bat` y luego `iniciar.bat`.

La guía completa está en [aplicacion/LEEME.md](aplicacion/LEEME.md).

## Pruebas

```
pip install pytest pypdf -r requirements.txt -r requirements-red.txt
python -m pytest
```

## Carpetas

- `aplicacion/`: el código, las plantillas y las pruebas.
- `instalador/`: la fuente del instalador para Windows (NSIS) y el texto de los manuales. Las capturas de los manuales no se incluyen; sin ellas, los manuales se generan solo con texto.

## Datos personales

Este repositorio no contiene datos reales: los nombres y documentos de las pruebas son inventados. Al usar la aplicación, los datos y las claves quedan en la carpeta `datos` del servidor, que `.gitignore` excluye. No la subas a ningún repositorio.

## Derechos de autor

Copyright © 2026 Diego Bautista Pulido. Todos los derechos reservados. El código se publica solo para consulta: no se permite usarlo, copiarlo, modificarlo ni distribuirlo sin autorización escrita. El nombre y el logo HumanXperience tampoco se pueden usar. Las librerías de terceros conservan sus propias licencias. El texto completo está en [LICENSE](LICENSE).
