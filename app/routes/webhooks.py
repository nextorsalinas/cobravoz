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


async def _handle_pey_webhook(request: Request) -> dict[str, object]:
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
        parsed = json.loads(raw_body.decode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Payload JSON inválido") from exc

    event = parsed.get("data", parsed) if isinstance(parsed, dict) and isinstance(parsed.get("data"), dict) else parsed
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Payload JSON inválido")

    event_type = str(event.get("type") or parsed.get("type") or "")
    codi_qr_id = str(event.get("codiQrId") or event.get("codi_qr_id") or "")
    transaction_id = str(event.get("transactionId") or event.get("transaction_id") or "")
    paid_at = _format_paid_at(event.get("datePaid") or event.get("date_paid"))

    logger.info(
        "Pey webhook received: path=%s type=%s codiQrId=%s transactionId=%s",
        request.url.path,
        event_type,
        codi_qr_id,
        transaction_id,
    )

    if event_type and event_type != "codi.qr.payment_received":
        return {"received": True, "ignored": True, "type": event_type}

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

    logger.info(
        "Pey webhook matched: cobro_id=%s codiQrId=%s newly_paid=%s estado=%s",
        record.id,
        codi_qr_id,
        newly_paid,
        record.estado,
    )

    if newly_paid:
        confirmed_cita = repo.confirm_cita_by_qr_id(codi_qr_id)
        resumen = repo.get_resumen_dia()
        await hub.broadcast_ui("cobro_paid", record.model_dump())
        if confirmed_cita is not None:
            await hub.broadcast_ui("cita_updated", confirmed_cita.model_dump())
        await hub.broadcast_ui("resumen_updated", resumen.model_dump())
        if confirmed_cita is not None:
            await hub.announce_to_voice(
                f"Pago CoDi recibido de {record.cliente} por ${record.amount:,.2f} pesos. "
                f"La cita de {confirmed_cita.servicio} para {confirmed_cita.fecha_hora} quedó confirmada."
            )
        else:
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


@router.post("/pey")
async def pey_webhook(request: Request) -> dict[str, object]:
    """Primary Pey webhook endpoint (/webhooks/pey)."""
    return await _handle_pey_webhook(request)


@router.post("")
async def pey_webhook_root(request: Request) -> dict[str, object]:
    """Alias webhook endpoint (/webhooks) in case /pey is omitted in Pey portal."""
    return await _handle_pey_webhook(request)
