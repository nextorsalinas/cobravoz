# CobraVoz — Ajustes, Análisis Técnico y Backlog de Funcionalidades

Documento vivo para aterrizar la arquitectura v2 de **CobraVoz**, registrar hallazgos reales de integración y planear nuevas funcionalidades antes y después del Hackatón México 2026 de Pey (cierre: **15 de diciembre de 2026**).

---

## 1. Cambios aplicados (v2 — CobraVoz Presencial)

- **Identidad y marca:** El proyecto adopta el nombre comercial **CobraVoz**, evitando usar "CoDi" o "pey" en el nombre comercial para cumplir estrictamente con la regla de marca del hackatón (se menciona *"Impulsado por CoDi vía Pey"* solo de forma descriptiva).
- **Cobro 100% presencial en mostrador (se omite WhatsApp):** La clienta está frente al mostrador (tablet, laptop o celular del negocio), escanea el QR CoDi directo en pantalla desde su app bancaria y recibe confirmación inmediata. Se elimina la fricción y el riesgo operativo de plantillas/APIs de WhatsApp.
- **Stack unificado en GCP + Gemini Live:** Backend en **Python + FastAPI**, voz bidireccional con **Gemini Live** (dictado + tool calling + confirmación hablada al recibir el webhook), base de datos en **Cloud Firestore** y despliegue en **GCP Cloud Run** bajo el proyecto dedicado `cobravoz-2026` (número `117608184519`).
- **Seguridad de credenciales:** Se movió `PEY_API_KEY` fuera de `codi.txt` hacia `.env` y se crearon `.env.example` y `.gitignore`.

### Hallazgos de la prueba controlada de $0.01 MXN (2026-12-08)

Se probó `POST https://api.pey.mx/codi/qr` con la llave productiva almacenada en `.env`:

| Intento | Payload clave | Código HTTP | Respuesta real de Pey | Aprendizaje / Acción |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `amount: 0.01`, `expiration: 300`, `numRef: "00001"` | `400` (`INVALID_PARAMETER`) | `"Expiration must be 0 (no expiration) or at least 360 seconds (6 minutes)"` | El campo `expiration` debe ser `0` o `>= 360` segundos. |
| 2 | `amount: 0.01`, `expiration: 360`, `numRef: "00001"` | `400` (`INVALID_STATE`) | `"API key does not have CoDi enabled"` | La API key autentica bien, pero requiere habilitar CoDi en [portal.pey.mx/finance/codi](https://portal.pey.mx/finance/codi). |

> **Bloqueo inmediato (P0):** Antes de empezar el backend de QR, hay que activar CoDi para esta API key en el portal de Pey (y recuperar el `webhook-signature` secret), luego repetir la prueba de `$0.01` para capturar la estructura exacta de la respuesta `200/201` (si devuelve imagen base64, URL o cadena CoDi cruda).

---

## 2. Arquitectura UI/UX: Harness de cobro + panel inferior en tiempo real

### Pantalla principal (Harness de cobro)
Enfocada al 100% en recibir la orden (por voz con Gemini Live o texto de respaldo) y ejecutar el cobro sin distracciones ni exponer ingresos mientras la clienta está frente al mostrador:
- **Estado A (Listo):** Botón principal de micrófono (Gemini Live), transcripción en vivo del mensaje recibido y campo de texto rápido (fallback para jurados sin micrófono).
- **Estado B (Cobro activo):** QR CoDi en grande, monto, concepto, chip de categoría auto-clasificada y cuenta regresiva (`expiration >= 360 s` o `0`).
- **Estado C (Webhook recibido):** Confirmación visual en verde con folio (`transactionId` / `numRef`), anuncio hablado por Gemini Live y pulso de actualización en el dock inferior.

### Dock / ícono inferior en tiempo real (colapsable)
- **Barra colapsada:** Muestra en vivo el total de ingresos del día, número de cobros, indicador de conexión y botón de privacidad (`👁`) para ocultar el monto cuando la clienta escanea el QR.
- **Bottom Sheet desplegable al toque:**
  1. **Resumen del día:** Total pagado vs. pendiente y conteo de cobros.
  2. **Desglose por categorías:** Barras en tiempo real por categoría (tocar una categoría filtra la lista inferior).
  3. **Conceptos / movimientos recientes:** Hora, cliente, concepto, badge de categoría, tipo (`servicio` | `apartado`), monto y estado (`Pagado` / `Pendiente` / `Expirado`).

### Catálogo de categorías confirmado (auto-clasificadas por Gemini Live)
La dueña no necesita dictar la categoría; Gemini Live clasifica automáticamente cada cobro dentro de este catálogo fijo:
- `Peinados`
- `Cortes`
- `Uñas`
- `Maquillaje`
- `Servicio capilar`
- *(Fallback automático: `Otros`, para productos o pruebas rápidas como `$0.01`.)*

> **Nota de modelado:** `apartado` se guarda en el campo `tipo` (`servicio` | `apartado`) y no como categoría exclusiva, para poder registrar por ejemplo *"apartado de $100 para maquillaje el sábado"* conservando la categoría `Maquillaje`.

---

## 3. Nuevo análisis técnico y de producto

### Por qué este pivote hace el proyecto mucho más fuerte
1. **Mejor ajuste al problema real:** En una estética de mostrador, el cuello de botella al terminar un corte o tinte es tener las manos ocupadas o sucias mientras se cobra. Dictar *"cobra $250 a Ana por tinte"* y que el QR aparezca al instante resuelve un dolor real sin intermediarios.
2. **Menos superficie de falla para el 15 de diciembre:** Al omitir WhatsApp desaparecen dependencias externas (verificación de Meta, costos por conversación, sesiones de Twilio o enlaces rotos en celular). Con el jueves 10 pausado por VoicePharma Build Day, tienes **5 días efectivos de desarrollo**; concentrarte en mostrador + Gemini Live duplica la probabilidad de un demo impecable.
3. **Efecto "wow" ideal para el video de 3 minutos:** En un solo plano se ve: dictado por voz → QR en pantalla → escaneo con app bancaria → webhook de Pey → pantalla en verde + **Gemini Live hablando**: *"¡Listo! Se recibió el pago de $250 de Ana por tinte"*.

### Riesgos técnicos y mitigaciones clave

1. **WebSockets de Gemini Live en GCP Cloud Run**
   - *Riesgo:* Cloud Run cierra conexiones WebSocket por timeout corto si no se configura bien, o distribuye el reconnect en otra instancia si hay memoria en RAM.
   - *Mitigación:* Desplegar con `--timeout=3600`, `--session-affinity` y `--min-instances=1` durante la evaluación/demo para evitar cold starts al abrir el micrófono. Manejar reconexión limpia y estado fuera de memoria (en base de datos).

2. **Notificación en vivo del webhook al cliente de mostrador y a Gemini Live**
   - *Riesgo:* El webhook `POST /webhooks/pey` llega de servidor a servidor desde Pey; debe reflejarse al instante tanto en la UI como en la sesión activa de Gemini Live.
   - *Mitigación:* Al recibir y verificar `webhook-signature` en FastAPI:
     1. Actualizar estado en base de datos (`pendiente` → `pagado`) de forma idempotente usando `codiQrId` / `transactionId`.
     2. Empujar el evento por WebSocket/SSE a la pantalla del mostrador.
     3. Inyectar un mensaje de sistema o respuesta de tool/contexto a la sesión de Gemini Live conectada para que anuncie el pago en voz alta.

3. **Elección de base de datos: Firebase / Cloud Firestore vs. Supabase**
   - *Qué dicen los requisitos del hackatón (`plan.txt`):* Para el track principal **no exigen Supabase ni Firebase**; tienes libertad total de base de datos. La restricción de AWS (CDK, Lambda, API Gateway y DynamoDB) aplica **únicamente** si compites por los bounties opcionales de AWS.
   - *Opción A — Firebase / Cloud Firestore (recomendada en GCP):* Corre dentro del mismo ecosistema de GCP que Cloud Run (IAM nativo sin credenciales extra), ofrece actualizaciones en tiempo real nativas para el dock inferior y capa gratuita amplia para el hackatón.
   - *Opción B — Supabase:* Alternativa válida solo si ya tuvieras un proyecto/plantilla lista o quisieras SQL directo para agregaciones.
   - *Decisión sugerida:* Cerrar **Firebase / Cloud Firestore** para mantener todo en GCP.

4. **Demo pública usable por el jurado (sin teléfono mexicano o sin micrófono)**
   - *Riesgo:* Un jurado podría abrir la demo pública desde una laptop sin micrófono o sin permisos de audio, o probar la creación del QR sin tener app bancaria mexicana con CoDi activa.
   - *Mitigación:*
     - Incluir **entrada de texto rápida** junto al botón de micrófono (*"Escribe o dicta el cobro"*) para invocar exactamente la misma lógica de cobro.
     - Incluir chips/atajos de prueba rápida (ej. *"Tinte $250"*, *"Corte $180"*, *"Apartado $100"*).
     - Mostrar claramente los datos del cobro generado (`codiQrId`, `numRef`, expiración y estado en vivo).

5. **Declaración de componentes (requisito obligatorio de entrega)**
   - Si reutilizas el cliente/wrapper de Gemini Live o utilidades de audio de **VoicePharma**, decláralo de forma explícita en el apartado *"Declaración de componentes"* al subir el proyecto en `pey.build`.

---

## 4. Roadmap y nuevas funcionalidades

### P0 — MVP obligatorio para entregar el 15 de diciembre
- [x] Habilitar CoDi en la API key en `portal.pey.mx/finance/codi` y repetir prueba controlada de `$0.01` *(Verificado 2026-12-09 vía Cloud Run: HTTP 200, `codi_qr_id: 35e02bc5e2`, `num_ref: 00003`, QR Banxico renderizado y guardado en Firestore)*.
- [ ] Obtener y configurar `PEY_WEBHOOK_SECRET` para validar el header `webhook-signature`.
- [x] Configurar **Cloud Firestore** en el proyecto GCP `cobravoz-2026` (`us-central1`, `FIRESTORE_NATIVE`) + habilitar APIs (`run`, `firestore`, `cloudbuild`, `artifactregistry`) y definir esquema de `cobros` (`id`, `codi_qr_id`, `num_ref`, `cliente`, `concepto`, `categoria`, `monto`, `tipo`, `cita_fecha`, `estado`, `transaction_id`, `paid_at`, `created_at`).
- [x] Backend FastAPI: `POST /api/cobros`, `POST /api/cobros/texto`, `GET /api/cobros`, `GET /api/resumen-dia`, `POST /webhooks/pey` y canal en tiempo real (`/ws/events`).
- [x] Integración **Gemini Live** (`/ws/voice`, micrófono bidireccional + tool calling `crear_cobro` y `consultar_resumen` + anuncio hablado cuando llega el webhook, con soporte Vertex AI ADC activo en Cloud Run).
- [x] UI Harness de mostrador: pantalla principal con 3 estados (listo / QR CoDi grande / pagado), fallback de entrada por texto, dock inferior en tiempo real con botón de privacidad (`👁`) y Bottom Sheet con ingresos, conceptos y desglose por categorías.
- [x] Despliegue público en **GCP Cloud Run** (`us-central1`, HTTPS requerido por Pey para webhooks y por el navegador para micrófono):
  - Demo pública: `https://cobravoz-5xu652u6ya-uc.a.run.app` (alias regional: `https://cobravoz-117608184519.us-central1.run.app`)
  - Webhook Pey: `https://cobravoz-5xu652u6ya-uc.a.run.app/webhooks/pey`
- [x] **Guardrails financieros y Evals (`app/services/guardrails.py`, `tests/test_evals.py`):**
  - Tope máximo de `$2,000.00 MXN` por cobro/adelanto (`MAX_CHARGE_AMOUNT=2000`).
  - Anti-duplicado de `30 s` para cobros idénticos pendientes (`DEDUP_WINDOW_SECONDS=30`).
  - Rate limit por IP (`15` operaciones/min, HTTP `429`).
  - Bloqueo de *prompt injection*, montos negativos/faltantes y solicitudes fuera de alcance.
  - Suite automatizada de evals con 40 pruebas en verde (`tests/test_app.py` + `tests/test_evals.py`).
- [x] **Orquestador unificado (`CobraVoz` + `Citas` + `Pendientes/Adelantos`) y PWA instalable (`manifest.webmanifest`, `sw.js`).**

### P1 — Diferenciadores de alto impacto (ideales para el demo si da tiempo)
- [ ] **Consulta de corte de caja por voz:** Preguntar *"¿cuánto llevo cobrado hoy?"* o *"¿cuánto va de uñas?"* y que Gemini Live consulte el tool `consultar_resumen` y responda hablado.
- [ ] **Catálogo rápido de servicios de la estética:** Lista de precios base por categoría (`Peinados`, `Cortes`, `Uñas`, `Maquillaje`, `Servicio capilar`) inyectada en el contexto de Gemini Live para entender dictados sin monto explícito (*"cobra un corte básico a Sofía"* → `$180`).
- [ ] **Corrección y cancelación por voz antes del pago:** Poder decir *"perdón, cámbialo a $300"* o *"cancela ese cobro"* para invalidar el intento en UI y regenerar el QR correcto.
- [ ] **Apartados con fecha de cita:** Cuando el cobro sea un apartado (*"cobra $100 de apartado a Laura para el sábado"*), guardarlo etiquetado como `apartado` con su fecha de cita y mostrarlo en una pestaña/sección aparte del tablero.
- [ ] **Comprobante visual en pantalla:** Al confirmarse el pago, mostrar tarjeta tipo ticket con `concepto`, `monto`, `numRef`, `transactionId` y hora exacta de pago.

### P2 — Ideas futuras (post-hackatón)
- [ ] Modo multi-estación / multi-estilista (saber quién atendió cada servicio y comisiones internas).
- [ ] Impresión térmica Bluetooth del ticket o exportación de corte diario en CSV/PDF.
- [ ] Recordatorio de saldo restante cuando la clienta regresa a liquidar un apartado previo.

---

## 5. Nuevas funcionalidades por agregar (buzón abierto)

> Usa esta sección para ir sumando cualquier funcionalidad nueva que quieras añadir o refinar en CobraVoz. Dime qué quieres agregar y la pasamos a `P0`, `P1` o `P2` con su diseño técnico:

- *(Pendiente de tus próximas ideas...)*
