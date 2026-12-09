"""Shared orchestration for creating charges and broadcasting updates."""

from __future__ import annotations

import uuid

from app.models import CobroCreate, CobroRecord
from app.services.db import CobroRepository, utc_now_iso
from app.services.parser import classify_category
from app.services.pey import PeyClient
from app.services.realtime import RealtimeHub


async def execute_create_cobro(
    payload: CobroCreate,
    pey_client: PeyClient,
    repo: CobroRepository,
    hub: RealtimeHub,
) -> CobroRecord:
    """Create a CoDi QR via Pey, persist it, and broadcast to the live UI."""
    qr_result = await pey_client.create_codi_qr(
        amount=payload.amount,
        concept=payload.concept,
        expiration=payload.expiration,
        num_ref=payload.num_ref,
    )
    categoria = payload.categoria or classify_category(payload.concept)
    record = CobroRecord(
        id=str(uuid.uuid4()),
        codi_qr_id=qr_result.codi_qr_id,
        num_ref=qr_result.num_ref,
        amount=round(payload.amount, 2),
        concept=payload.concept,
        cliente=payload.cliente,
        categoria=categoria,
        tipo=payload.tipo,
        cita_fecha=payload.cita_fecha,
        estado="pendiente",
        expiration=qr_result.expiration,
        qr_image_data_url=qr_result.qr_image_data_url,
        qr_raw=qr_result.qr_raw,
        created_at=utc_now_iso(),
    )
    repo.create_cobro(record)

    resumen = repo.get_resumen_dia()
    await hub.broadcast_ui("cobro_created", record.model_dump())
    await hub.broadcast_ui("resumen_updated", resumen.model_dump())
    return record
