"""Webhook endpoint for real-time Pey CoDi payment notifications."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request

from app.services.db import utc_now_iso
from app.services.pey import verify_webhook_signature

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _format_paid_at(raw_date: object) -> str:
    if isinstance(raw_date, (int, float)):
        return datetime.fromtimestamp(float(raw_date), tz=timezone.utc).isoformat()
    if isinstance(raw_date, str) and raw_date.strip():
        return raw_date.strip()
    return utc_now_iso()


@router.post("/pey")
async def pey_webhook(request: Request) -> dict[str, object]:
    """Receive and process Pey CoDi payment webhooks idempotently."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    hub = request.app.state.hub

    raw_body = await request.body()
    sig_header = request.headers.get("webhook-signature")
    if not settings.pey_webhook_secret:
        logger.warning("PEY_WEBHOOK_SECRET not configured; skipping signature verification.")
    elif not verify_webhook_signature(raw_body, sig_header, settings.pey_webhook_secret):
        raise HTTPException(status_code=401, detail="Firma webhook-signature inválida")

    try:
        event = json.loads(raw_body.decode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Payload JSON inválido") from exc

    event_type = str(event.get("type") or "")
    if event_type != "codi.qr.payment_received":
        return {"received": True, "ignored": True, "type": event_type}

    codi_qr_id = str(event.get("codiQrId") or "")
    transaction_id = str(event.get("transactionId") or "")
    paid_at = _format_paid_at(event.get("datePaid"))

    if not codi_qr_id:
        raise HTTPException(status_code=400, detail="Falta codiQrId en el webhook")

    record, newly_paid = repo.mark_paid_by_qr_id(
        codi_qr_id=codi_qr_id,
        transaction_id=transaction_id,
        paid_at=paid_at,
    )
    if record is None:
        logger.warning("Webhook received for unknown codiQrId=%s", codi_qr_id)
        return {"received": True, "matched": False, "codiQrId": codi_qr_id}

    if newly_paid:
        resumen = repo.get_resumen_dia()
        await hub.broadcast_ui("cobro_paid", record.model_dump())
        await hub.broadcast_ui("resumen_updated", resumen.model_dump())
        await hub.announce_to_voice(
            f"Pago CoDi recibido de {record.cliente} por ${record.amount:,.2f} pesos "
            f"por {record.concept} (categoría {record.categoria})."
        )

    return {
        "received": True,
        "matched": True,
        "newly_paid": newly_paid,
        "cobro_id": record.id,
        "estado": record.estado,
    }
