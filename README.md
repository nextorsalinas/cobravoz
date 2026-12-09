# CobraVoz

Harness de cobro presencial por voz para negocios de mostrador (demo: **Alexandra Pink**), impulsado por **CoDi vía Pey**, **Gemini Live** y **Google Cloud Run + Cloud Firestore**.

## Flujo principal

1. **Voz o texto en mostrador:** La dueña dicta *"cobra $250 a Ana por tinte"* con **Gemini Live** (o lo escribe en el fallback de texto).
2. **Extracción y clasificación automática:** El sistema extrae monto, clienta, concepto, tipo (`servicio` | `apartado`) y clasifica automáticamente en `Peinados`, `Cortes`, `Uñas`, `Maquillaje`, `Servicio capilar` u `Otros`.
3. **QR CoDi real (`POST https://api.pey.mx/codi/qr`):** Muestra el código QR en grande en el mostrador para que la clienta pague desde su app bancaria.
4. **Confirmación instantánea (`POST /webhooks/pey`):** Valida `webhook-signature`, actualiza **Cloud Firestore** de forma idempotente, notifica la UI por WebSocket (`/ws/events`), actualiza el indicador inferior en tiempo real y anuncia el pago por voz vía Gemini Live.

## Demo pública

- **Aplicación:** https://cobravoz-5xu652u6ya-uc.a.run.app
- **Webhook Pey:** `https://cobravoz-5xu652u6ya-uc.a.run.app/webhooks/pey`

## Variables de entorno

Copia `.env.example` a `.env` y configura tus claves (`.env` está excluido por `.gitignore`):

```dotenv
PEY_API_KEY=...
PEY_API_BASE_URL=https://api.pey.mx
PEY_WEBHOOK_SECRET=...
GEMINI_API_KEY=...
GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025
GEMINI_TEXT_MODEL=gemini-2.5-flash
GCP_PROJECT_ID=cobravoz-2026
FIRESTORE_COLLECTION=cobros
```

## Ejecución local y pruebas

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

## Despliegue en GCP Cloud Run

```powershell
gcloud run deploy cobravoz --source=. --project=cobravoz-2026 --region=us-central1 --allow-unauthenticated --session-affinity --timeout=3600
```
