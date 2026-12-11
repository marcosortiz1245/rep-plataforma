# REP 4.1 - piloto operativo local

**Solo datos sinteticos. No desplegar en produccion.** Complementa la plataforma publica REP 4.0, que permanece independiente. No se conectan bancos, PayPhone, Make, Google Calendar ni servicios sanitarios. No se emiten certificados, no se habilitan prestaciones reales y no se realizan pagos a colaboradores.

## Inicio local

Requiere Python 3.11 o superior. Crear un entorno virtual e instalar `pip install -r requirements.txt`. Configure variables de entorno con valores de prueba, por ejemplo:

```bash
export REP_ENV=local
export REP_ADMIN_EMAIL=admin@example.test
export REP_ADMIN_PASSWORD='Cambiar-por-clave-sintetica-local'
export REP_INVITE_CODE='invitacion-de-prueba'
uvicorn app:app --host 127.0.0.1 --port 8000
```

Abrir http://127.0.0.1:8000. El piloto usa SQLite local; no subir bases de datos ni secretos a GitHub. Las cuentas solo admiten correos `.test`; el entorno `production` esta bloqueado intencionalmente. El administrador inicial se crea al primer arranque. No utilizar contrasenas reales. No publicar esta aplicacion en una URL publica.

## Operaciones

- Academy: gestion editorial, cuentas por invitacion, matricula, progreso declarado y evaluacion. Solicitud de certificacion con verificacion manual simulada. Los cursos historicos permanecen como borradores. No hay emision de certificado real ni QR de validez.
- Admin: rutas protegidas, control de roles, validacion CSRF, cookies de sesion, trazabilidad de operaciones, sin cache del panel.
- Pay: productos con precio fijado en servidor. Una orden por producto por cuenta de prueba. Aviso de comprobante no equivale a pago. Solo un administrador puede conciliar con monto exacto y referencia sintetica unica. El contrato de confirmacion de PayPhone comprueba estado, importe, moneda, identificador de comercio, identificador del proveedor y codigo de autorizacion. No llama a la API.
- Agenda: dos profesionales ficticios, franjas de 45 minutos empezando en horas en punto, bloqueo atomico de una franja y confirmacion administrativa simulada. No es una integracion de disponibilidad real de Google Calendar ni un sistema de atencion clinica. No ingresar datos de pacientes. No hay recordatorios, cancelaciones o enlace de videollamada real.
- Conecta: registro y validacion de tareas administrativas sinteticas, sin remuneracion ni pago por derivacion. No incluye liquidaciones monetarias.

## Pruebas

`python test_pilot.py` verifica el flujo academico completo. `python test_ops.py` ejecuta 60 comprobaciones del flujo de operaciones: autenticacion, autorizacion, integridad del precio, conciliacion, referencia duplicada, reserva duplicada, tareas y respuesta de pago simulada. Ambas pruebas crean bases de datos temporales y se limpian al finalizar. Las pruebas de integracion local no sustituyen la revision de seguridad, PostgreSQL, concurrencia distribuida o pruebas contra el proveedor.

## Puertas de salida a produccion (no habilitadas)

1. Infraestructura: servicio backend separado, PostgreSQL persistente, copias de seguridad y restauracion probada, HTTPS, migraciones, monitorizacion y presupuesto aprobado. No usar el almacenamiento efimero de un plan gratuito para dinero ni datos reales. No modificar el sitio estatico hasta validar el backend.
2. Identidad: verificacion de correo, MFA para administradores, recuperacion de acceso, gestion de permisos de menor privilegio, procedimientos de acceso y eliminacion de datos, auditoria y retencion. Revision independiente de seguridad.
3. PayPhone: alta de comercio, aplicacion WEB, dominio y URL de respuesta registrados, credenciales exclusivamente en variables de entorno seguras, impuestos y facturacion verificados, pruebas en ambiente autorizado, conciliacion servidor a servidor. No aceptar un retorno del navegador como evidencia. Confirmar transacciones dentro de la ventana del proveedor; manejar reversos, fallos de red, duplicados y reembolsos. Referencias: https://docs.payphone.app/boton-de-pago y https://docs.payphone.app/configuracion-de-ambiente-y-credenciales.
4. Agenda: profesionales habilitados, autorizacion de acceso a calendarios, consentimiento y protocolos para menores de edad, gestion de crisis, privacidad, reserva con idempotencia, reintentos seguros, cancelaciones y confirmacion con enlace privado. No activar el escenario de Make en error con pacientes reales.
5. Conecta: validacion etica, juridica y contractual en Ecuador; remunerar exclusivamente servicios autorizados, reales y documentados, independientes de decisiones clinicas. No activar el incentivo por mera derivacion.
6. Campus: validar derechos de materiales, horas reales, requisitos de aprobacion, facturacion y proceso de emision y revocacion antes de certificar. No liberar accesos de pago solo por un comprobante.
