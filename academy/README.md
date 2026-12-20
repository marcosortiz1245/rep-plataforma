# REP Academy

El portal estático muestra las 14 capacitaciones revisadas y REP EHEP Academy. El servicio Python ofrece un catálogo dinámico, inscripciones, seguimiento privado y el panel de Academy. Las fichas históricas indican cuándo falta confirmar la disponibilidad de un curso grabado.

## Prueba local

Desde la raíz del repositorio, instala `academy/requirements.txt` en un entorno virtual. Para ejecutar la suite de integración instala también `httpx`.

```sh
python -m unittest academy.test_academy -v
python -m uvicorn academy.app:app --host 127.0.0.1 --port 3000
```

- Catálogo: `/#academy`. El modo predeterminado admite solicitudes con correos ficticios `.test` y mantiene los correos en el registro local de prueba.
- Administración: `/academy/admin`. Configura `REP_ACADEMY_ADMIN` con un correo `.test` y `REP_ACADEMY_ADMIN_SECRET` con un valor aleatorio de 32 caracteres o más. El panel permite editar una ficha y verificar su aparición en el catálogo. Las pruebas generan su propia clave efímera.
- La prueba integrada cubre solicitudes concurrentes, persistencia después de reiniciar, comprobantes repetidos, referencia bancaria repetida, conciliación parcial, matrícula, bienvenida en cola, aula y referencia de certificado.

### Piloto de EHEP y Esquemas

Arranca Academy con `REP_ACADEMY_MODE=preview`, `REP_ACADEMY_QA_PILOT=1` y una base SQLite nueva mediante `REP_ACADEMY_DB`. Usa datos ficticios. En `/academy/perfil`, crea un perfil con un correo `.test`. Actívalo desde el enlace y confirma la contraseña elegida durante el registro. Después podrás iniciar sesión, actualizar tu nombre y gestionar tus solicitudes. El piloto muestra los enlaces de activación y recuperación en el navegador y registra el correo simulado en la base de prueba.

Para repetir las integraciones contra PostgreSQL, define `REP_ACADEMY_TEST_DSN` hacia una instancia desechable. Instala `psycopg[binary]` y ejecuta la misma suite. Ejecuta `node --test academy/apps-script/Code.test.cjs` para probar HMAC, cuotas y reintentos sin Google Workspace.

Con Playwright y Chromium puedes repetir la validación comercial con `python academy/qa_payment_browser.py`. El ensayo abre la API en loopback y prepara un administrador efímero. Usa SQLite temporal por defecto. Para comprobar PostgreSQL, apunta `REP_ACADEMY_BROWSER_TEST_DSN` a una base vacía y desechable llamada `academy_browser_qa` en la misma máquina. El navegador prueba primero EHEP y después Esquemas con la misma cuenta ficticia, bloquea las conexiones externas y comprueba los formularios públicos sin enviar respuestas.

Desde el mismo perfil, solicita un cupo en EHEP y otro en Esquemas. En el panel administrativo, aprueba cada cupo con un importe y unas instrucciones ficticias. Antes de esa aprobación, el seguimiento bloquea los comprobantes. EHEP admite un comprobante por el total confirmado. Para la modalidad mensual de Esquemas, indica en el panel qué meses cubre el importe, por ejemplo `2026-11, 2026-12`. Después de conciliar el abono y confirmar la matrícula, puedes autorizar otra mensualidad en la misma inscripción. El enlace al aula aparece en el seguimiento tras la autorización del equipo.

## Operación

1. Verifica la edición y disponibilidad de una capacitación antes de abrir inscripciones. La ficha permite configurar un formulario público de inscripción comprobado o utilizar el formulario centralizado. Los formularios externos conservan su propia operación y sus resultados quedan fuera de las métricas de la inscripción centralizada.
2. El participante confirma su correo al activar su perfil o al abrir el seguimiento de una solicitud anterior. REP revisa el cupo, comprueba la membresía si se solicitó una tarifa preferencial y registra el precio y las instrucciones autorizadas. Los abonos se reciben por separado cuando la oferta lo requiere.
3. El equipo compara el comprobante con el abono efectivamente recibido. Registra en el panel el importe exacto y la referencia bancaria única. La confirmación de matrícula requiere que todo el importe acordado esté conciliado, o que el importe aprobado sea cero.
4. La matrícula genera un correo de bienvenida en la cola. El estado «Aceptado por el servidor de correo» identifica aceptación de Google MailApp. Si el estado es «Requiere revisión» o permanece en «En despacho», verifica la evidencia en el proveedor antes de reenviar. El botón de despacho solo procesa correos que siguen en cola.
5. Para el aula, autoriza e invita al correo verificado en Classroom y documenta la evidencia en el panel. El participante podrá ver el enlace privado desde el seguimiento de su solicitud. Configura Classroom con acceso restringido a usuarios invitados. Para certificados, verifica los requisitos y registra la referencia única de la emisión institucional.

### Permisos del panel

Configura cuentas individuales en la variable secreta `REP_ACADEMY_OPERATORS`. Su valor es un objeto JSON cuyas claves son los correos de los operadores. Cada valor contiene `secret` con una clave individual de al menos 32 caracteres y `roles` con una lista de permisos. Usa únicamente cuentas `.test` en vista previa. Las operaciones registran el correo del operador en la auditoría.

| Rol | Operación |
| --- | --- |
| `catalog` | Editar fichas, formularios, precios, promociones, docentes, imágenes y videos |
| `academic` | Confirmar matrículas, autorizar aulas y registrar certificados |
| `finance` | Revisar cupos, conciliar abonos, tramitar cancelaciones sin pago y exportar el reporte agregado |
| `mail` | Revisar la cola y reintentar los trabajos elegibles |

La cuenta principal aprueba qué ofertas pueden aceptar solicitudes dentro de REP. La oferta requiere una tarifa general explícita, incluso cuando es gratuita. Para un curso grabado también requiere disponibilidad y aula confirmadas. Una edición por un operador de catálogo exige que la cuenta principal vuelva a aprobar la oferta.

El CSV financiero agrupa por capacitación. Incluye solicitudes, matrículas, solicitudes con al menos un abono verificado, comprobantes pendientes e importes verificados en centavos USD. Las respuestas de formularios externos permanecen en Drive.

## Render Free y Neon

El sitio estático `rep-plataforma` conserva el catálogo y las pantallas públicas. El servicio web gratuito procesa inscripciones en PostgreSQL. Render puede reactivar el servicio después de un período de inactividad. Las bases de `smoke` y `production` se separan en los esquemas `rep_academy_smoke` y `rep_academy`.

- Build: `python -m pip install -r academy/requirements.txt`.
- Start: `python -m uvicorn academy.app:app --host 0.0.0.0 --port "$PORT" --workers 1`.
- Health check: `/healthz`.
- Variables: `REP_ACADEMY_DATABASE_URL` con el DSN PostgreSQL de Neon y TLS, `REP_ACADEMY_PUBLIC_ORIGIN=https://rep-plataforma.onrender.com`, `REP_ACADEMY_ADMIN` y una clave aleatoria de al menos 32 caracteres en `REP_ACADEMY_ADMIN_SECRET`.
- `REP_ACADEMY_MODE=smoke` mantiene el correo en la cola simulada y admite solo correos `.test`. Para la apertura real se necesita aprobar el despliegue de Apps Script y el uso de `production`. El esquema se inicializa en el arranque.
- `REP_ACADEMY_PROFILES=1` habilita el perfil único en el servicio. La inscripción con perfil usa el origen de la API para mantener la sesión en una cookie privada. Conserva los formularios externos de las fichas mientras se autoriza el cambio de cada oferta.

### Autorizar el correo de REP

1. En la cuenta institucional, crea un proyecto en [Google Apps Script](https://script.google.com/) y copia `apps-script/Code.gs` y el manifiesto `apps-script/appsscript.json`.
2. En **Configuración del proyecto → Propiedades del script**, guarda una clave aleatoria de al menos 32 caracteres con el nombre `REP_ACADEMY_MAIL_SECRET`. Guarda la misma clave como variable secreta en Render.
3. Despliega como **Aplicación web**, ejecutada por la cuenta institucional, con acceso **Cualquiera**. La aplicación autentica cada solicitud con una firma HMAC y un límite de antigüedad. Autoriza únicamente el permiso de envío `script.send_mail`.
4. En Render, guarda el URL terminado en `/exec` en `REP_ACADEMY_MAIL_URL`. Una vez autorizada la verificación institucional, usa un buzón de prueba controlado por REP. Evita registrar enlaces privados y claves en tickets o bitácoras externas.
5. Ante falta de cuota o bloqueo transitorio, reintenta el trabajo en cola con el mismo identificador. Apps Script guarda el estado en las propiedades del proyecto. Si quedó en despacho tras un error ambiguo, contrasta primero la entrega con Google. Supervisa tanto la cuota de correo como el espacio disponible en las propiedades del proyecto.

La autorización de Classroom y la emisión de certificados siguen siendo tareas institucionales verificadas por operadores. Los pagos continúan por transferencia manual, sin pasarela automática.
