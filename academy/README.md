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

## Operación

1. Verifica la edición y disponibilidad de una capacitación antes de abrir inscripciones. La ficha permite configurar un formulario público de inscripción comprobado o utilizar el formulario centralizado. Los formularios externos conservan su propia operación y sus resultados quedan fuera de las métricas de la inscripción centralizada.
2. El participante confirma su correo desde el enlace privado de seguimiento. REP revisa el cupo, verifica la membresía si se solicitó una tarifa preferencial y registra el precio y las instrucciones autorizadas. Los abonos se reciben por separado cuando la oferta lo requiere.
3. El equipo compara el comprobante con el abono efectivamente recibido. Registra en el panel el importe exacto y la referencia bancaria única. La confirmación de matrícula requiere que todo el importe acordado esté conciliado, o que el importe aprobado sea cero.
4. La matrícula genera un correo de bienvenida en la cola. El estado «Aceptado por el servidor de correo» identifica aceptación de Google MailApp. Si el estado es «Requiere revisión» o permanece en «En despacho», verifica la evidencia en el proveedor antes de reenviar. El botón de despacho solo procesa correos que siguen en cola.
5. Para el aula, autoriza e invita al correo verificado en Classroom y documenta la evidencia en el panel. El participante podrá ver el enlace privado desde el seguimiento de su solicitud. Configura Classroom con acceso restringido a usuarios invitados. Para certificados, verifica los requisitos y registra la referencia única de la emisión institucional.

## Render Free y Neon

El sitio estático `rep-plataforma` conserva el catálogo y las pantallas públicas. El servicio web gratuito procesa inscripciones en PostgreSQL. Render puede reactivar el servicio después de un período de inactividad. Las bases de `smoke` y `production` se separan en los esquemas `rep_academy_smoke` y `rep_academy`.

- Build: `python -m pip install -r academy/requirements.txt`.
- Start: `python -m uvicorn academy.app:app --host 0.0.0.0 --port "$PORT" --workers 1`.
- Health check: `/healthz`.
- Variables: `REP_ACADEMY_DATABASE_URL` con el DSN PostgreSQL de Neon y TLS, `REP_ACADEMY_PUBLIC_ORIGIN=https://rep-plataforma.onrender.com`, `REP_ACADEMY_ADMIN` y una clave aleatoria de al menos 32 caracteres en `REP_ACADEMY_ADMIN_SECRET`.
- `REP_ACADEMY_MODE=smoke` mantiene el correo en la cola simulada y admite solo correos `.test`. Para la apertura real, configura Apps Script y cambia a `production`. El esquema de producción se inicializa en el arranque.
- El acceso administrativo usa la URL del servicio web. El formulario y el seguimiento hacen llamadas desde la URL estática pública autorizada por CORS.

### Autorizar el correo de REP

1. En la cuenta institucional, crea un proyecto en [Google Apps Script](https://script.google.com/) y copia `apps-script/Code.gs` y el manifiesto `apps-script/appsscript.json`.
2. En **Configuración del proyecto → Propiedades del script**, guarda una clave aleatoria de al menos 32 caracteres con el nombre `REP_ACADEMY_MAIL_SECRET`. Guarda la misma clave como variable secreta en Render.
3. Despliega como **Aplicación web**, ejecutada por la cuenta institucional, con acceso **Cualquiera**. La aplicación autentica cada solicitud con una firma HMAC y un límite de antigüedad. Autoriza únicamente el permiso de envío `script.send_mail`.
4. En Render, guarda el URL terminado en `/exec` en `REP_ACADEMY_MAIL_URL`. Verifica recepción en un buzón institucional autorizado con un alias de prueba. No introduzcas enlaces de seguimiento ni claves en tickets o registros.

La autorización de Classroom y la emisión de certificados siguen siendo tareas institucionales verificadas por operadores. Los pagos continúan por transferencia manual, sin pasarela automática.

### Regresión local de cobros simulados

Desde la raíz ejecuta `python -m unittest academy.test_academy`. Para repetir en PostgreSQL crea una base desechable llamada `academy_test` en 127.0.0.1 puerto 5432 con usuario local postgres y ejecuta `REP_ACADEMY_TEST_PG=1 python -m unittest academy.test_academy`. Cada caso utiliza un esquema nuevo. Retira el clúster desechable tras la prueba.

Con PostgreSQL, preview usa rep_academy_preview, smoke conserva rep_academy_smoke y production conserva rep_academy. Antes de desplegar, confirmar modo y permisos existentes. Si preview antes usaba rep_academy, revisar con el custodio los datos previos y conservar un respaldo. El cambio no copia ni elimina registros.

### Comprobación previa al cambio de modo

El panel privado muestra el modo efectivo y los requisitos de configuración pendientes. Para revisar el entorno del servicio candidato antes de arrancar, ejecutar desde su raíz:

```sh
python -c 'from academy.app import deployment_checks; missing=[k for k,v in deployment_checks().items() if not v]; print(missing); raise SystemExit(bool(missing))'
```

Esta comprobación no envía mensajes ni abre conexiones de base de datos. Una lista vacía solo valida configuración. Revisar que el origen público coincida exactamente con el sitio y el origen API con el servicio, ambos sin rutas. La rama del blueprint corresponde a academy-render-free. No sincronizar este blueprint ni cambiar el modo sin autorización de producción. El modo smoke también devuelve preview=true. La respuesta pública por sí sola no distingue smoke de preview.

### Recorrido comercial aislado

Con una base PostgreSQL desechable academy_test en 127.0.0.1 puerto 5432, instalar las dependencias de Academy, httpx y Playwright. Desde la raíz, ejecutar `CHROMIUM=/usr/bin/chromium python -m academy.check_enrollments`. Usar un proceso independiente y Python sin optimizaciones. El ensayo exige las 15 fichas abiertas del corte del 19 de diciembre de 2026. Si vence una edición, comprobar su estado antes de preparar una nueva edición de ensayo.

El proceso carga la lógica comercial solo en memoria, usa un esquema aleatorio en la base local y sustituye el envío por un buzón en memoria. Chromium intercepta el sitio y la API. Todos los demás destinos se bloquean. El importe de USD 1 sirve exclusivamente para probar conciliación. Se alternan tarifas y anchos de pantalla. El administrador actúa por API. La prueba termina al comprobar el enlace de aula sintético y el reporte, sin visitar Classroom. La comprobación de asistencia gratuita se ejecuta aparte con `python -m unittest academy.test_academy.AcademyTest.test_live_attendance_without_purchase`.
### Verificar el puente sin enviar mensajes

La comprobación requiere la misma versión de academy/apps-script/Code.gs en el despliegue institucional y la API candidata. Usar la URL del despliegue web que termina en /exec en REP_ACADEMY_MAIL_URL, nunca la dirección del editor. Mantener la clave únicamente en el gestor de secretos de Render y las propiedades privadas de Apps Script. No sustituir un despliegue institucional sin autorización.

El botón del panel privado comprueba una petición firmada sin dirección de correo ni contenido. La operación probe termina antes de enviar correo o escribir en la caché. El indicador de cuota solo informa si quedan envíos. La auditoría guarda el resultado sin destinatario, firma ni URL. Una versión anterior del script rechazará la comprobación. El éxito acredita conectividad, firma y cuota en ese instante. La recepción en buzón requiere evidencia independiente. En preview y smoke las colas simuladas no admiten despacho manual.

### Revisar aulas privadas

El panel lista las fichas sin URL de curso. Registrar el enlace directo https://classroom.google.com/c/ID. Se eliminan el índice de cuenta, parámetros de invitación y fragmentos al guardar y entregar. La ficha pública nunca incluye el aula. Antes de conceder acceso, comprobar curso, cohorte y estado activo en Google y la invitación individual al correo verificado. Registrar la evidencia sin códigos de acceso. La aplicación no agrega alumnos a Google ni consulta la lista de participantes.

Para comprobar el protocolo sin red, ejecutar `python -m unittest academy.test_bridge` con Node disponible. La prueba ejecuta Code.gs en un proceso local con servicios de Google simulados. Usar exclusivamente el script revisado del repositorio.

### Si se desconoce la ubicación del puente

En la cuenta institucional responsable, comprobar primero los proyectos de Apps Script, incluidos los vinculados a hojas de cálculo. Buscar la propiedad REP_ACADEMY_MAIL_SECRET sin revelar su valor. En el proyecto identificado, con el código revisado, ejecutar revisarAcademy desde el editor. El registro indica si detecta un despliegue /exec, una clave configurada y cuota. No registra la URL ni la clave. Verificar la versión y dirección exactas en Implementar > Gestionar implementaciones. No copiar una URL /dev ni reutilizar otro formulario. Si el proyecto no existe, se requiere un responsable institucional para crearlo y autorizar el permiso de envío. No cambiar el modo de Academy para probar el puente.
