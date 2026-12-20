# Estado del lanzamiento comercial de REP

[Actualización operativa y decisión de lanzamiento](CONTROL_LANZAMIENTO.md)

Evaluación del 18 de diciembre de 2026. El portal público se comprobó sobre `b05501c`. El piloto de Academy se actualizó a partir de esa base en la [PR 11](https://github.com/marcosortiz1245/rep-plataforma/pull/11). La candidata privada se ensayó en `7442e0e`. Cada repositorio conserva su propio despliegue.

## Academy

| Alcance | Evidencia y condición de apertura |
| --- | --- |
| Catálogo | 15 fichas, correspondientes a las 14 capacitaciones identificadas más EHEP. Incluye búsqueda y filtros. Los contadores de 43 en Esquemas y 29 en II DECE 2026–2027 cuentan personas inscritas. DECE 2027 es una ficha independiente. |
| Inscripción, cobros y seguimiento | Perfil reutilizable validado en EHEP y Esquemas. Incluye activación, contraseña, recuperación, cambio de nombre, solicitudes separadas y seguimiento de comprobantes, aula y certificados. EHEP admite un comprobante por el total aprobado. En Esquemas, REP aprueba primero los meses e importes aplicables, incluidos los meses ya cursados. El portal público conserva los formularios oficiales vigentes. |
| Conciliación | Los comprobantes se guardan en almacenamiento privado. Los abonos requieren revisión manual. Las pruebas cubren pagos parciales, duplicados, matrícula y condiciones de entrega. La candidata privada también cubre devolución y revocación. |
| Cierre comercial de Academy | Requiere aprobación por oferta, tarifas y políticas vigentes, materiales y docentes autorizados, permisos de aula y criterios de certificación. Las grabaciones históricas conservan la disponibilidad por confirmar hasta que REP valide derechos, acceso y precio. |
| Perfil y membresía | El perfil de Academy admite solicitar la tarifa preferencial. El equipo valida la elegibilidad. La gestión de membresías y la identidad de las demás unidades pertenecen a la candidata privada, que aún no comparte la sesión de Academy. |
| Forenses | La ficha pública conserva la agenda y la asistencia gratuita por el canal autorizado. La inscripción de ensayo, acceso protegido y paquete opcional se probaron en la candidata privada. La sala real y sus permisos se reservan para una comprobación autorizada por coordinación. |

## Diez unidades de la candidata privada

La candidata ejecuta rutas de catálogo en Chromium y un ciclo SQL sintético por unidad. La documentación de la candidata distingue los ensayos comerciales de la oferta habilitada. Ver [acta y pruebas de la candidata](https://github.com/marcosortiz1245/rep-plataforma-qa/blob/7442e0e/RELEASE_CANDIDATE_QA.md).

| Unidad | Comprobación en QA | Decisión operativa pendiente |
| --- | --- | --- |
| Academy | Oferta, pedidos, pagos manuales, entrega y devolución. Forenses y DECE separan los componentes de cada producto. | Confirmar cupos, vigencias, formularios, materiales y certificación. |
| Conecta | Solicitud de coordinación, retiro y privacidad por solicitante. Diez expedientes profesionales sintéticos revisados. | Validar el protocolo de consentimiento, revisión y publicación por el equipo responsable. |
| Marketing | Oferta por cotización y ruta de propuestas. | Aprobar tarifas, alcance y entregables. |
| Store | Catálogo y recorrido sintético de pedido y devolución. | Confirmar derechos, archivos, precios y entrega. |
| Membresías | Elegibilidad, vigencia y prueba de contratación. | Confirmar condiciones, beneficios y renovación. |
| EHEP | Pago único simulado, vigencia desde matrícula y revocación tras devolución. | Validar el aula, simuladores y materiales desde la sesión de estudiante designada. |
| Empresas | Cotización y ruta de propuestas. | Aprobar alcance, confidencialidad, contratos y precios. |
| Terapia | Coordinación comercial separada de atención y cupo ficticio. | Confirmar consentimiento, derivaciones, disponibilidad y protección de datos clínicos. |
| Kids | Navegación, catálogo y recorrido SQL sintético. | Confirmar disponibilidad, derechos y manejo de datos de menores. |
| Podcast | Contenido gratuito, navegación y recorrido SQL sintético. | Aprobar episodios, derechos y canales de distribución. |

El manifiesto revisado conserva 24 propuestas, seis precios registrados para revisión y cero ofertas de la candidata habilitadas. Todas las operaciones de pagos, correo y entrega de esta evaluación utilizaron datos de prueba. La publicación de profesionales en producción requiere cuentas reales verificadas y aprobación.

## Pruebas, infraestructura y automatizaciones

- Academy en SQLite y PostgreSQL desechable. Cobertura de concurrencia, permisos, tarifas y aprobación de la oferta, carga privada, inscripción de dos productos con una identidad y recuperación de contraseña. Chromium a 390 y 1280 px cubrió la consulta del catálogo, el buscador, el formulario, el comprobante y la recuperación.
- Apps Script y el cliente HTTP de Academy se verificaron con servicios simulados. La firma HMAC, destinatario único, cuota y reintentos se comprueban sin enviar mensajes. La red institucional, el despliegue de Apps Script y la cuota real requieren validación en una ventana autorizada. Para Make se requiere el inventario o una exportación de los escenarios y acceso de lectura. Sus conexiones, duplicados y ejecuciones siguen sin verificar.
- La candidata privada aprobó 205 pruebas de raíz y 207 pruebas de comercio, API y navegador, además de 6 pruebas JavaScript, 25 migraciones y las suites SQL. La restauración en un segundo PostgreSQL desechable comparó 27 y 26 tablas en las dos bases, incluidos los permisos y la propiedad. Quedan por validar la recuperación con un respaldo autorizado y los objetivos de pérdida de datos y recuperación de REP.
- El portal público respondió HTTP 200. Ambas API devolvieron inicialmente HTTP 502 con cabecera `x-render-routing: no-deploy`. Se restauraron desde sus mismas revisiones, primero `e4c314a` en QA y, con autorización posterior, `e7df1c9` en Academy. Las rutas de salud y catálogo de Academy volvieron a HTTP 200, con el CORS del portal y el panel protegido. Su catálogo responde en modo de ensayo. Neon confirmó el esquema aislado con cinco tablas y ausencia del esquema comercial. [Recuperación de QA](https://dashboard.render.com/web/srv-dcfmlh6tlv9c73e3o0i0/deploys/dep-dcipbo2vcj2c73c4hrag) · [Recuperación de Academy](https://dashboard.render.com/web/srv-dcinkavlot8c73agdgh0/deploys/dep-dciphb4s728c73drqitg).
- Se usaron los servicios existentes. Los dos servicios web de Render son Free. Esta revisión no añadió servicios ni planes. Falta confirmar las cuotas reales de Render, Neon, Workspace y Make para medir capacidad operativa. Las verificaciones de navegador incluyeron navegación, controles etiquetados y ausencia de desplazamiento horizontal en la pantalla probada. Quedan pendientes una auditoría completa de accesibilidad y pruebas de capacidad alojada.

## Despliegue, reversión y autorizaciones

1. Conserva en producción los formularios vigentes y el commit público verificado. Para promover Academy, designa la rama y el servicio de validación, verifica `GET /healthz`, el catálogo y la conexión al esquema previsto y mantén los accesos y pagos reales deshabilitados.
2. Ensaya el mismo commit con PostgreSQL aislado. Usa `REP_ACADEMY_MODE=smoke` y un esquema `rep_academy_smoke` separado de `rep_academy`. Verifica perfiles y permisos con cuentas ficticias sin publicar fichas ficticias. Confirma que Classroom, el correo y el seguimiento permanecen restringidos al titular o a su operador.
3. Antes de la apertura, Finanzas y operaciones aprueban conciliación, devoluciones, conservación de comprobantes y respaldo. Guarda un volcado lógico cifrado del esquema autorizado, comprueba su restauración en una base aislada y registra fecha, suma de verificación y responsable. Dirección y coordinación académica aprueban las ofertas, el material, los permisos del aula y las condiciones de acceso y certificación. Workspace autoriza el ensayo del puente institucional con un destinatario de prueba. Los cambios de cobro automático requieren una autorización específica.
4. Si falla la comprobación de salud, una inscripción, el aislamiento de cuentas o la conciliación, suspende las autorizaciones comerciales, conserva los formularios publicados y revierte el servicio al artefacto verificado. Si ya existen solicitudes nuevas, exporta y concílialas antes de revertir datos. Los cambios de tablas son aditivos y una reversión de código conserva los registros. Una restauración de datos necesita una decisión independiente de operaciones.
