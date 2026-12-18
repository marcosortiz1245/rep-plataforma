# REP Academy

La rama del PR #5 conserva el portal estático y añade un servicio Python que lo sirve junto con el catálogo dinámico, el formulario centralizado y el panel de Academy. El catálogo incluye las 14 capacitaciones revisadas y REP EHEP Academy. Las fichas históricas indican cuándo falta confirmar la disponibilidad de un curso grabado.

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

Arranca Academy con `REP_ACADEMY_MODE=preview`, `REP_ACADEMY_QA_PILOT=1` y una base SQLite nueva mediante `REP_ACADEMY_DB`. Usa únicamente datos ficticios. En `/academy/perfil`, crea y activa un perfil con un correo `.test`. Guarda el enlace privado que muestra QA para volver a entrar. El piloto simula la verificación del correo y no realiza envíos SMTP.

Desde el mismo perfil, solicita un cupo en EHEP y otro en Esquemas. En el panel administrativo, aprueba cada cupo con un importe y unas instrucciones ficticias. Antes de esa aprobación, el seguimiento bloquea los comprobantes. EHEP admite un comprobante por el total confirmado. Para la modalidad mensual de Esquemas, indica en el panel qué meses cubre el importe, por ejemplo `2026-11, 2026-12`. Después de conciliar el abono y confirmar la matrícula, puedes autorizar otra mensualidad en la misma inscripción. El enlace al aula aparece en el seguimiento tras la autorización del equipo.

## Operación

1. Verifica la edición y disponibilidad de una capacitación antes de abrir inscripciones. La ficha permite configurar un formulario público de inscripción comprobado o utilizar el formulario centralizado. Los formularios externos conservan su propia operación y sus resultados quedan fuera de las métricas de la inscripción centralizada.
2. El participante confirma su correo desde el enlace privado de seguimiento. REP revisa el cupo, verifica la membresía si se solicitó una tarifa preferencial y registra el precio y las instrucciones autorizadas. Los abonos se reciben por separado cuando la oferta lo requiere.
3. El equipo compara el comprobante con el abono efectivamente recibido. Registra en el panel el importe exacto y la referencia bancaria única. La confirmación de matrícula requiere que todo el importe acordado esté conciliado, o que el importe aprobado sea cero.
4. La matrícula genera un correo de bienvenida en la cola. El estado «Aceptado por el servidor de correo» identifica aceptación SMTP. Si el estado es «Requiere revisión» o permanece en «En despacho», verifica la evidencia en el proveedor antes de reenviar. El botón de despacho solo procesa correos que siguen en cola.
5. Para el aula, autoriza e invita al correo verificado en Classroom y documenta la evidencia en el panel. El participante podrá ver el enlace privado desde el seguimiento de su solicitud. Configura Classroom con acceso restringido a usuarios invitados. Para certificados, verifica los requisitos y registra la referencia única de la emisión institucional.

## Render

`rep-plataforma` se publica como **Static Site** desde `main`. El formulario centralizado requiere un **Web Service** que sirva este mismo HTML y la API en el mismo origen. Los servicios `rep-5-preview`, `rep-piloto-5` y `rep-admin-staging-z0zd` ejecutan otros pilotos. Conservan sus ramas y prestan soporte a sus flujos de prueba.

Configuración del Web Service una vez aprobado el despliegue:

- Build: `python -m pip install -r academy/requirements.txt`.
- Start: `python -m uvicorn academy.app:app --host 0.0.0.0 --port "$PORT" --workers 1`.
- Health check: `/healthz`.
- Entorno: `REP_ACADEMY_MODE=production` y `REP_ACADEMY_ORIGIN` con el origen HTTPS del servicio.
- Persistencia: monta un disco persistente y configura `REP_ACADEMY_DB` con una ruta absoluta en el volumen. Usa una sola instancia y configura copias de seguridad coherentes con SQLite y su registro WAL. Prueba la restauración antes de abrir el ingreso de datos reales.
- Administración: define `REP_ACADEMY_ADMIN` y `REP_ACADEMY_ADMIN_SECRET` en la configuración segura del servicio.
- Correo: configura `REP_ACADEMY_SMTP_HOST`, `REP_ACADEMY_SMTP_FROM`, `REP_ACADEMY_SMTP_PORT` si difiere de 465 y, cuando el proveedor lo exija, `REP_ACADEMY_SMTP_USER` y `REP_ACADEMY_SMTP_SECRET`. Verifica que el plan permita la salida al proveedor. Prueba la recepción con un buzón autorizado.
- La autorización de Classroom y la emisión de certificados son tareas institucionales verificadas por operadores. El panel registra evidencia y estado. El formulario recoge comprobantes de transferencias manuales.
