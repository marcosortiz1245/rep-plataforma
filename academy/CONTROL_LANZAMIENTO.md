# Decisión técnica del 18 de diciembre de 2026

**Mantener cerrada la apertura comercial.** El directo de Forenses requiere un ensayo con la sala y el formulario oficiales. La asistencia gratuita puede operar independientemente de la tienda si coordinación confirma el canal privado y el registro. Esta revisión sustituye el diagnóstico de disponibilidad de CIERRE_QA.md.

## Forenses • 19 de diciembre, hora de Ecuador continental

| Hora | Actividad |
|---|---|
| 08:30–09:00 | Apertura |
| 09:00–11:00 | Criminología |
| 11:15–13:15 | Psicología forense |
| 14:15–16:15 | Criminalística |
| 16:30–18:30 | Estrategia jurídica |
| 18:30–19:00 | Mesa y clausura |

Cuatro bloques de 120 minutos. El horario de la ficha pública incluye pausas. Las horas de conexión por sí solas no acreditan la certificación.

1. A las 07:30, coordinación comprueba el formulario desde una cuenta participante autorizada y confirma recepción de una única respuesta de ensayo. La consulta anónima devolvió 401 y la ficha pública no ofreció inscripción directa. Si falla, restringir el acceso a la lista confirmada y suspender altas nuevas hasta disponer de un registro oficial. No pedir transferencias para entrar.
2. A las 08:00, anfitrión y suplente prueban sonido, imagen, permisos, aforo y reconexión desde dos dispositivos por cada sala principal y alterna. Conservar los destinos solo en el canal privado aprobado. Si falta la alternativa o falla el acceso, comunicar la incidencia internamente y no anunciar disponibilidad.
3. A las 08:20 y antes de cada bloque, comprobar la entrada con una cuenta sin paquete. Si se corta el directo, el suplente intenta recuperar la sala. Tras dos minutos, coordinación verifica la alternativa y comunica el cambio solo a inscritos por el canal autorizado. Si ambas fallan, pausar, anotar el minuto de interrupción y anunciar la próxima actualización en diez minutos.
4. Si falla el servidor, seguir con la sala confirmada y una lista mínima protegida de asistentes. Anotar bloque, identificador y hora. Al recuperar, conciliar por evento y participante antes de reintentar. No reenviar mensajes de resultado incierto ni duplicar matrículas. Si no hay lista verificada, suspender la entrega de accesos.
5. Al cierre, revisar asistencia, interrupciones y evaluaciones. Para el paquete opcional anunciado de USD 5, separar solicitud, comprobante, conciliación bancaria, entrega y certificado. Una solicitud gratuita no se convierte en compra al reenviarla. El cambio posterior a paquete requiere gestión independiente. La entrega real de materiales, grabaciones y certificados sigue pendiente de validación.

## Matriz de control

| Área | Estado | Evidencia y límite |
|---|---|---|
| Restauración sintética y reinicio local | Completado y verificado | Dos bases de comercio y una de Academy recuperadas en otro clúster. Sin copia de producción. |
| Protección del directo y perfil | Implementado pendiente de validación | PR 11, commits 32c3692 y d2a0edb. Pruebas locales superadas. Falta ensayo alojado con correo y Classroom autorizados. |
| Registro y transmisión reales | Bloqueado | Falta validar recepción del formulario y ambas salas por bloque. |
| API comercial | Bloqueado | Salud 200 y CORS del portal correctos. El catálogo respondió preview=true, changes vacío. Neon mostró cinco tablas del esquema de ensayo, sin confirmación del esquema comercial. |
| Cobros, correo, publicaciones y aulas reales | Pendiente de autorización | Mantener desactivados hasta comprobar operación y permisos. |
| Administración y automatización | Implementado pendiente de validación | Permisos por capacidad en Academy. Falta correspondencia completa con las cinco áreas, verificación institucional y panel común. Make devolvió cero escenarios en el equipo consultado. No se acreditó su cobertura en otros equipos. |

### Catálogo público

El HTML servido coincidió con main b05501c. Se comprobaron las 15 rutas en Chromium a 390 y 1366 píxeles sin desbordamiento horizontal. El recuento incluye enlaces auxiliares y comprobantes. No implica apertura comercial.

| Oferta | Resultado de la ficha |
|---|---|
| Conducta Suicida, EHEP | Un enlace de formulario por ficha. Ambos devolvieron 401 en consulta anónima. |
| Esquemas, DECE 2027 | Dos enlaces por ficha. No se validó una inscripción individual completa. |
| Forenses, Parejas, DECE 2026–2027 | Sin enlace directo a formulario ni alta central detectados en las fichas. |
| Neuropsicología, TCC, Modelos, Digitalización, ABA, Prevención, Congreso de Neuropsicología, ADOS-2 y ADI-R | Ocho fichas sin alta directa detectada. Confirmar disponibilidad, precios, docentes, derechos y medios antes de abrir. |

De 13 destinos distintos de Forms encontrados en la web y FUENTES.md, 12 respondieron 401 y uno mostró un formulario DECE con 200. No se enviaron respuestas. Un 401 anónimo puede indicar restricciones de sesión. No demuestra que el formulario haya caducado.

### Diez unidades de QA

Fuente en rep-plataforma-qa, revisión 7442e0e, production/catalog/consolidated_review.json. Hay 24 ofertas de revisión, 6 con precio fijo y 0 habilitadas. En cada fila, S indica una operación sintética de la prueba SQL de diez unidades. La contratación usa un cliente de ensayo. Pago incluye importe erróneo, repetición y devolución total. Entrega comprueba permisos y revocación según modalidad. Administración comprueba la cola de revisión. Seguridad comprueba ausencia de acceso anticipado. Cada fila queda **bloqueada** para venta.

| Producto | Catálogo | Registro | Contratación | Pago | Entrega | Administración | Seguridad | Pruebas | Condición comercial pendiente |
|---|---:|---|---|---|---|---|---|---|---|
| Academy | 3 | Perfil local | S | S | S | S | S | SQL y web | Cupos, DECE por separado, aula y certificados |
| Conecta | 2 | 10 revisados en ensayo | S | S | S | S | S | SQL y web | Consentimiento, agenda y publicación |
| Marketing | 3 | Cliente de ensayo | S | S | S | S | S | SQL y web | Cotizaciones y entregables |
| Store | 4 | Cliente de ensayo | S | S | S | S | S | SQL y web | Derechos y descarga |
| Membresías | 2 | Cliente de ensayo | S | S | S | S | S | SQL y web | Vigencia, renovación e identidad compartida |
| EHEP | 1 | Perfil local | S | S | S | S | S | SQL y web | Comprobante total probado, falta aula y simuladores |
| Empresas | 3 | Cliente de ensayo | S | S | S | S | S | SQL y web | Contratos y confidencialidad |
| Terapia | 2 | Cliente de ensayo | S | S | S | S | S | SQL y web | Disponibilidad y privacidad clínica |
| Kids | 2 | Cliente de ensayo | S | S | S | S | S | SQL y web | Derechos y protección de menores |
| Podcast | 2 | Cliente de ensayo | S | S | S | S | S | SQL y web | Permisos y distribución |

## Pruebas y fallos

- Local antes del cambio, main público 2 aprobadas, API e7df1c9 2, PR 11 original 5, main QA 89 y 7 omitidas. PR 92 inicial 180 aprobadas, 26 omitidas y una descarga de certificado fallida con 503. Se instalaron dependencias de la vista previa, se habilitaron Chromium y PostgreSQL locales y se repitió sobre la candidata de QA con contenido idéntico.
- Local QA final, 205 pruebas de raíz, 207 de producción incluidas las de navegador, 6 de Node y 437 históricas con 4 carreras PostgreSQL. Cero omisiones en esas ejecuciones finales. 25 migraciones de comercio sobre base vacía, 10 archivos SQL de regresión, aula aislada y ensayo profesional con diez filas revisadas. Sin altas en el directorio alojado. La prueba histórica de arranque exigió instancia desechable. Se ejecutó con base local precreada y comprobación de existencia en lugar de creación desde el usuario de la aplicación.
- Local PR 11, ejecutar python -m pytest -q academy con SQLite y repetir con REP_ACADEMY_TEST_DSN de PostgreSQL desechable. Seis pruebas por motor. Cinco pruebas de Apps Script con node --test academy/apps-script/Code.test.cjs. Con Playwright y Chromium, python academy/qa_browser.py ensaya activación, EHEP, Esquemas, Forenses, cambio de modalidad, recuperación de contraseña e inicio de sesión a dos anchos. Se corrigieron el orden de autenticación y el selector de recuperación del ensayo. La sesión de Academy no incluye todavía las membresías de toda REP.
- Seguridad, pip-audit detectó 42 avisos en Pillow 12.3.0. Tras actualizar a 13.0.0, la resolución auditada de Academy quedó sin avisos conocidos. También pasaron pip-audit de los requisitos QA y npm audit de auth-ui. La versión instalada en Render queda por verificar. Se revisaron consultas parametrizadas, sesiones, origen, cabeceras, comprobantes y permisos. No hay certificación exhaustiva contra XSS, CSRF o inyección. Las pruebas simuladas cubren HMAC, cuota y reintentos. Comprobar la cola y el estado bancario antes de repetir operaciones.
- PostgreSQL 17 local, esquema de la API actualizado de cinco a nueve tablas conservando el producto de control. La primera recuperación durante las pruebas detectó roles diferentes. Al repetir en reposo se verificaron 27 y 26 tablas en las dos bases con 3212 y 3256 comparaciones de permisos y objetos. En Academy coincidieron dos registros de ensayo y el hash del volcado de datos normalizado tras restaurar. El seguimiento privado sobrevivió al reinicio local.
- CI remota no verificada. QA alojado devolvió 502 no-deploy. Tras redesplegar e4c314a, salud 200 en modo sintético y aula 401 sin sesión. La diferencia con 7442e0e se limita a documentación y prueba de navegador. No se ensayaron sesiones privadas alojadas, transmisión, pagos, correos ni permisos reales.

## Promoción, reversión y límites

1. Mantener rep-plataforma/main como fuente del portal. PR 11 contiene b05501c. La API en Render sigue academy-render-free con despliegue automático, aunque render.yaml menciona main. Alinear la configuración en un cambio controlado antes de promover. La candidata QA contiene las aportaciones 85–92 y difiere de main QA en 164 archivos. Promover por componente y contrato con pruebas, sin copiar bases, sesiones ni catálogos completos.
2. Verificar REP_ACADEMY_MODE, REP_ACADEMY_DATABASE_URL, REP_ACADEMY_ORIGIN o RENDER_EXTERNAL_URL, REP_ACADEMY_PUBLIC_ORIGIN, REP_ACADEMY_ADMIN, REP_ACADEMY_ADMIN_SECRET, REP_ACADEMY_OPERATORS, REP_ACADEMY_MAIL_URL, REP_ACADEMY_MAIL_SECRET, REP_ACADEMY_QA_PILOT y REP_ACADEMY_PROFILES. No activar el piloto en producción. Comprobar la versión del puente antes de permitir correos de perfil.
3. Antes del cambio real, congelar escrituras, guardar copia cifrada de datos y permisos, verificar su restauración aislada y comprobar el historial de migraciones. Ensayar el mismo artefacto y validar perfiles cruzados, importes, notificación y seguimiento. Si hay pérdida de datos, accesos indebidos o errores, cerrar altas y envíos, volver al artefacto anterior compatible, comprobar salud, catálogo y conciliación. No sobrescribir registros nuevos. Recuperar en rama separada si los datos requieren reparación.
4. [Render Free](https://render.com/docs/free) suspende por inactividad a los 15 minutos y comparte 750 horas al mes por espacio. Dos servicios continuos pueden agotar el cupo. [Neon Free](https://neon.com/pricing) anuncia 100 CU-horas mensuales por proyecto. Validar plan, espacio, conexiones y ventana de recuperación. [Apps Script](https://developers.google.com/apps-script/guides/services/quotas) publica hasta 1500 destinatarios diarios por usuario Workspace sujeto a condiciones. Consultar la cuota restante antes del evento. Evitar reenvíos automáticos de resultado incierto. No se contrataron servicios.

## Revisión tras el horario previsto de Forenses

El cierre programado fue el 19 de diciembre de 2026 a las 19:00 de Ecuador continental. La candidata cierra altas gratuitas a esa hora y conserva las solicitudes anteriores. El paquete académico requiere aprobación comercial y disponibilidad confirmada. La verificación de agenda acredita la hora prevista. La realización, asistencia, grabaciones y certificación requieren evidencia de coordinación.

La consulta agregada del 20 de diciembre UTC confirmó que la base aislada de QA ya tiene un programa cargado. Devolvió cero participantes, recursos, certificados y preguntas aprobadas, y ninguna evaluación configurada. En el mismo entorno se observaron seis ofertas comerciales de revisión, cero habilitadas, cero pedidos comerciales y cero movimientos de pago. La consulta se limitó a estados y totales.

| Componente | Fuente y promoción |
|---|---|
| Fichas, formularios y contadores públicos | `rep-plataforma/main` en `b05501c`. Los formularios vigentes y sus respuestas permanecen como fuente de las inscripciones externas. Los contadores de Esquemas y II DECE representan personas inscritas. |
| Academy con perfil | PR 11. Cada registro central tiene una referencia separada. Finanzas puede exportar el agregado de solicitudes, matrículas, comprobantes pendientes e importes conciliados. La vigencia EHEP se calcula a partir de la fecha de matrícula auditada y aplica 180 días en hora de Ecuador continental. El equipo que administra Classroom gestiona los permisos del aula. |
| Operación privada y catálogo comercial transversal | Candidata `7442e0e` de `rep-plataforma-qa`. Los PR 90, 91 y 92 se integraron. Las comprobaciones remotas de comercio e histórica para los PR 90 y 91 y la de comercio del PR 92 concluyeron correctamente. La vista desplegada mantiene `e4c314a`. La diferencia posterior incluye el ensayo de navegador del directo y la documentación. |
| Identidad y matrículas | Academy tiene perfiles propios. QA utiliza el sujeto verificado por Neon Auth y el registro privado de matrículas. Mantener los registros de origen al promover. Para vincular ambos, exigir una sesión vigente de cada cuenta, una asociación única y auditable entre identificadores y pruebas de revocación. El mismo correo por sí solo no autoriza acceso ni traspaso. |

Render recuperó Academy con el mismo artefacto `e7df1c9`. El despliegue posterior `b41792e` responde HTTP 200 en salud y catálogo, en modo de ensayo. La consulta de Neon verificó la conexión y el esquema de ensayo de cinco tablas. El panel devolvió HTTP 401 sin operador. El 19 de diciembre a las 19:41 UTC, el registro de Render confirmó `REP_QA_BRIDGE ready` en un diagnóstico firmado sin destinatario. Falta validar la recepción de un correo institucional controlado, designar el servicio de validación de la nueva rama y aprobar las pruebas de operación real. [Despliegue del diagnóstico](https://dashboard.render.com/web/srv-dcinkavlot8c73agdgh0/deploys/dep-dcjdrku7bikc73f02nf0).

## Validación comercial por navegador de la PR 11

Se sirvió el código de la candidata `c371542` en el entorno Cloud de QA existente, con modo de piloto para EHEP y Esquemas, datos ficticios y almacenamiento local desechable. La vista privada de Render pertenece a otro repositorio y sigue atendiendo su revisión. La salud de Render y el catálogo permiten comprobar disponibilidad del servicio existente. La validación comercial de la candidata se hizo en Cloud.

| Recorrido | Evidencia comprobada |
|---|---|
| EHEP | Alta de perfil, solicitud, aprobación del cupo por USD 30 de prueba, carga de un comprobante ficticio, matrícula rechazada mientras estaba pendiente, conciliación, matrícula y enlace de un aula ficticia. El seguimiento muestra la vigencia y lo protege con sesión. |
| Esquemas | Mismo perfil y referencia propia. Aprobación conjunta de noviembre y diciembre, comprobante conciliado, matrícula y mensualidad posterior de enero. Repetir la solicitud devuelve la misma referencia. |
| Portal público | Los formularios oficiales de EHEP, Esquemas y DECE permanecen como destinos de inscripción y comprobantes según cada ficha. El ensayo comprueba las rutas incluso con la API no disponible. |

Chromium aprobó ambos recorridos a 390 y 1366 px con SQLite y PostgreSQL 18, con las dependencias de Academy instaladas. En PostgreSQL quedaron dos solicitudes de EHEP, dos de Esquemas, seis comprobantes ficticios verificados y cero correos aceptados por un proveedor. También pasaron seis pruebas de integración por motor, cinco del puente simulado y el recorrido de Forenses previo al cierre con fecha de prueba.

Para repetir el ensayo, consulta los comandos de [pruebas locales](README.md#piloto-de-ehep-y-esquemas). Los destinos reales de Classroom y la entrega de correo institucional necesitan una identidad de ensayo autorizada. Hasta completar esa comprobación y aprobar una oferta, conserva los formularios oficiales, la transferencia manual y la conciliación independiente.
