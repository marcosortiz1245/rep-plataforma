# REP 4.2 - servidor administrativo de pruebas

Este entorno NO es produccion. La web publica de REP permanece en main y no se modifica. Los datos, cuentas, pagos, profesionales, citas y certificados del piloto son exclusivamente sinteticos. No conectar bancos, PayPhone, Google Calendar, Make ni datos reales.

## Render

- Blueprint: `render-staging.yaml`, rama `rep-4-1-piloto`, sincronizacion y despliegue automaticos desactivados.
- Servicio web gratuito con PostgreSQL gratuito de 1 GB, acceso a la base solo por red privada. Render genera tres secretos independientes y el URL de conexion; nunca guardarlos en GitHub. No existe fallback a SQLite en el servidor.
- PostgreSQL gratuito expira a los 30 dias, no tiene copias de seguridad administradas y no es apto para produccion. El servidor gratuito puede suspenderse por inactividad. Revisar los limites y el presupuesto en Render antes de activar recursos.
- La capa externa exige autenticacion HTTP Basic: usuario `rep-staging` y contrasena `REP_STAGE_PASSWORD` en Environment del servicio. Luego iniciar sesion con `admin@example.test` y `REP_ADMIN_PASSWORD` del mismo panel. Consultar `REP_INVITE_CODE` solo para invitar cuentas sinteticas. No enviar secretos por chat o por correo.
- `/healthz` comprueba la conexion a la base; `/robots.txt` impide rastreo. El resto de rutas exige la clave de acceso externa. La aplicacion mantiene sus roles y CSRF. Cookies marcadas Secure en el entorno alojado. No divulgar la URL a usuarios finales.

## Validacion

Se ejecutan las dos suites originales y la prueba nueva del control de acceso durante el build, usando exclusivamente SQLite temporal o una aplicacion ficticia. Una vez desplegado, confirmar el health check, verificar que el acceso anonimo devuelva 401 y comprobar las tablas y persistencia en PostgreSQL. Estas pruebas no son una auditoria de seguridad ni demuestran conformidad sanitaria.

## Antes de produccion

Aprobar presupuesto de servidor y base persistente sin caducidad; configurar backups y restauracion, migraciones, MFA, recuperacion y verificacion de correo, autorizacion, registros y retencion; auditar seguridad; conectar proveedores de cobro y agenda con credenciales separadas; validar requisitos legales, consentimiento y funcionamiento clinico. Mantener Conecta sin remuneraciones hasta aprobacion juridica. El modo `production` permanece bloqueado en el codigo.
