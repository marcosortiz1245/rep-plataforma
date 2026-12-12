# REP Core 4.4 — piloto autónomo

## Propósito
Una sola identidad REP reutilizada entre Academy, membresías y servicios. Los nuevos controles funcionan sin Make, Forms, Classroom, correo ni API bancaria. **Solo datos sintéticos `.test`**: no es una versión de producción ni un sistema de cobro. Mantener REP 4.3 pública y REP 4.2 de pruebas hasta validar la siguiente versión.

## Alcance
- `rep_core.py`: utiliza las cuentas, cursos, matrículas, progreso y órdenes del piloto existente. Incorpora vigencia anual de membresía autorizada contra orden conciliada, políticas de acceso por curso (abierto, incluido para miembros o formación especial), compra individual opcional, matrícula inicial y saldo o pago íntegro, recepción y revisión separadas, referencia única compartida con las operaciones y certificados, y exportación JSON privada.
- `app.py`: integra las políticas en el catálogo y en las rutas de matrícula, materiales, progreso, evaluación y certificación. Los cursos publicados anteriormente mantienen su modalidad abierta; una política nueva se define antes de publicar. La caducidad de membresía conserva los registros de progreso pero suspende el acceso que dependía de esa vigencia.
- Certificación incluida: si la política de una formación especial contempla certificado en el total, exigir pago completo y aprobación académica, sin segunda orden de pago. Todavía requiere revisión final y no emite certificados.
- `test_core.py`: 140 comprobaciones con FastAPI TestClient y una base SQLite temporal, sin datos reales. También se repitieron `test_pilot.py` y `test_ops.py` (60 comprobaciones).

## Ejecutar localmente
Python 3.11 o superior. Crear un entorno virtual e instalar `requirements.txt` y `httpx` para pruebas. Desde `pilot/` ejecutar `python test_pilot.py`, `python test_ops.py`, `python test_core.py`. Para iniciar el piloto: configurar `REP_ENV=local`, `REP_ADMIN_EMAIL` con una dirección sintética `.test`, `REP_ADMIN_PASSWORD` (12–128 caracteres), `REP_INVITE_CODE` y opcionalmente `DATABASE_URL` SQLite local; ejecutar `uvicorn app:app --host 127.0.0.1 --port 8000`. No compartir secretos en el repositorio. Los ejemplos de contraseñas en pruebas son ficticios y nunca deben reutilizarse.

## Navegación de prueba
- `/admin/nucleo`: políticas en borradores, activación de vigencia sobre órdenes conciliadas, revisión de comprobantes y exportación.
- `/mi-membresia`: estado de vigencia de la cuenta.
- `/curso/{id}/pagos`: orden, abono y saldo sintético. Para $35 con matrícula aprobada de $5, acepta $5 seguido de $30 o $35 de una vez. No confundir comprobante con conciliación.
- `/admin/nucleo/exportar`: exportación JSON con huella SHA-256, protegida por rol y sin hashes de contraseñas, sesiones ni intentos de inicio de sesión. No es una copia de seguridad restaurable ni una firma criptográfica; proteger el archivo exportado. Todavía falta probar restauración integral y cifrado de copias.

## Decisiones y límites
Reutilizar el mismo registro de identidades y la misma protección de referencia conciliada; no migrar ni duplicar bases de participantes reales. Las órdenes académicas se separan de órdenes generales para soportar abonos, ambas comparten la tabla de reclamación de referencias. La tabla de órdenes generales anterior permite una orden por usuario y servicio; la renovación anual real requiere migración controlada de ese esquema, y no se simula reutilizando una orden ya empleada. La pertenencia se autoriza tras conciliación y se calcula desde el día de aprobación hasta el aniversario exclusivo (29 de febrero: 28 de febrero en año no bisiesto). El acceso tras matrícula se habilita solo con política aprobada. Las devoluciones, corrección de referencias rechazadas, actualizaciones de políticas, importación de registros históricos, recuperación de cuentas, MFA, privacidad y retención, pruebas de concurrencia PostgreSQL, verificación de correo, seguridad de producción, restauración, entrega automática de Gmail y acceso Classroom siguen pendientes. Los enlaces de material externos que se muestran a usuarios autorizados deben tener sus propios permisos. La prueba local no certifica un despliegue PostgreSQL ni una integración bancaria. Render staging usa una base gratuita que vence el 10/01/2027. No activar usuarios reales o contratar recursos sin aprobación.
