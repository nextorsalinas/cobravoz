"""Repository for CobraVoz charges backed by Cloud Firestore with in-memory fallback."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Optional

from app.config import CATEGORIES, Settings
from app.models import (
    CategoriaResumen,
    ChargeStatus,
    CobroRecord,
    ResumenDia,
)

logger = logging.getLogger(__name__)


def _today_prefix() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class CobroRepository:
    """Persists and aggregates charges in Cloud Firestore or an in-memory store."""

    def __init__(self, settings: Settings, force_memory: bool = False) -> None:
        self._collection_name = settings.firestore_collection
        self._lock = Lock()
        self._memory: dict[str, CobroRecord] = {}
        self._client: Any = None
        self.backend_name = "memory"

        if not force_memory and settings.gcp_project_id:
            try:
                from google.cloud import firestore  # type: ignore

                client = firestore.Client(project=settings.gcp_project_id)
                # Lightweight call to verify credentials lazily or keep client ready.
                self._client = client
                self.backend_name = "firestore"
                logger.info(
                    "CobroRepository initialized with Firestore project=%s collection=%s",
                    settings.gcp_project_id,
                    self._collection_name,
                )
            except Exception as exc:
                logger.warning(
                    "Firestore unavailable (%s); using in-memory repository.",
                    exc,
                )

    def create_cobro(self, record: CobroRecord) -> CobroRecord:
        """Store a new charge record."""
        if self._client is not None:
            try:
                self._client.collection(self._collection_name).document(record.id).set(
                    record.model_dump()
                )
                return record
            except Exception as exc:
                logger.warning("Firestore write failed (%s); falling back to memory.", exc)
                self._client = None
                self.backend_name = "memory"

        with self._lock:
            self._memory[record.id] = record
        return record

    def get_cobro(self, cobro_id: str) -> Optional[CobroRecord]:
        """Retrieve a charge by its internal ID."""
        if self._client is not None:
            try:
                snap = self._client.collection(self._collection_name).document(cobro_id).get()
                if snap.exists:
                    return CobroRecord.model_validate(snap.to_dict())
                return None
            except Exception as exc:
                logger.warning("Firestore read failed (%s); falling back to memory.", exc)
                self._client = None
                self.backend_name = "memory"

        with self._lock:
            return self._memory.get(cobro_id)

    def find_by_codi_qr_id(self, codi_qr_id: str) -> Optional[CobroRecord]:
        """Look up a charge by Pey's codiQrId."""
        if self._client is not None:
            try:
                docs = (
                    self._client.collection(self._collection_name)
                    .where("codi_qr_id", "==", codi_qr_id)
                    .limit(1)
                    .stream()
                )
                for doc in docs:
                    return CobroRecord.model_validate(doc.to_dict())
                return None
            except Exception as exc:
                logger.warning("Firestore query failed (%s); falling back to memory.", exc)
                self._client = None
                self.backend_name = "memory"

        with self._lock:
            for item in self._memory.values():
                if item.codi_qr_id == codi_qr_id:
                    return item
        return None

    def list_today(
        self,
        categoria: Optional[str] = None,
        estado: Optional[str] = None,
    ) -> list[CobroRecord]:
        """List charges created today, sorted newest first."""
        today = _today_prefix()
        items = self._list_all_raw()
        filtered = [
            item
            for item in items
            if item.created_at.startswith(today)
            and (categoria is None or item.categoria == categoria)
            and (estado is None or item.estado == estado)
        ]
        filtered.sort(key=lambda item: item.created_at, reverse=True)
        return filtered

    def update_status(
        self,
        cobro_id: str,
        estado: ChargeStatus,
        transaction_id: Optional[str] = None,
        paid_at: Optional[str] = None,
    ) -> Optional[CobroRecord]:
        """Update status and payment metadata of an existing charge."""
        current = self.get_cobro(cobro_id)
        if current is None:
            return None

        updated = current.model_copy(
            update={
                "estado": estado,
                "transaction_id": transaction_id or current.transaction_id,
                "paid_at": paid_at or current.paid_at,
            }
        )
        if self._client is not None:
            try:
                self._client.collection(self._collection_name).document(cobro_id).set(
                    updated.model_dump()
                )
                return updated
            except Exception as exc:
                logger.warning("Firestore update failed (%s); falling back to memory.", exc)
                self._client = None
                self.backend_name = "memory"

        with self._lock:
            self._memory[cobro_id] = updated
        return updated

    def mark_paid_by_qr_id(
        self,
        codi_qr_id: str,
        transaction_id: str,
        paid_at: str,
    ) -> tuple[Optional[CobroRecord], bool]:
        """Idempotently mark a charge as paid by its codiQrId.

        Returns (record, newly_paid).
        """
        existing = self.find_by_codi_qr_id(codi_qr_id)
        if existing is None:
            return None, False
        if existing.estado == "pagado":
            return existing, False
        updated = self.update_status(
            existing.id,
            estado="pagado",
            transaction_id=transaction_id,
            paid_at=paid_at,
        )
        return updated, True

    def get_resumen_dia(self) -> ResumenDia:
        """Compute daily totals and category breakdown for the bottom dock."""
        today_records = self.list_today()
        pagados = [r for r in today_records if r.estado == "pagado"]
        pendientes = [r for r in today_records if r.estado == "pendiente"]
        apartados = [r for r in today_records if r.tipo == "apartado" and r.estado != "cancelado"]

        total_pagado = round(sum(r.amount for r in pagados), 2)
        total_pendiente = round(sum(r.amount for r in pendientes), 2)

        totals_by_cat: dict[str, float] = {cat: 0.0 for cat in CATEGORIES}
        counts_by_cat: dict[str, int] = {cat: 0 for cat in CATEGORIES}
        for record in pagados:
            totals_by_cat[record.categoria] = round(
                totals_by_cat.get(record.categoria, 0.0) + record.amount, 2
            )
            counts_by_cat[record.categoria] = counts_by_cat.get(record.categoria, 0) + 1

        por_categoria: list[CategoriaResumen] = []
        for cat in CATEGORIES:
            cat_total = totals_by_cat[cat]
            pct = round((cat_total / total_pagado) * 100, 1) if total_pagado > 0 else 0.0
            por_categoria.append(
                CategoriaResumen(
                    categoria=cat,  # type: ignore[arg-type]
                    total=cat_total,
                    conteo=counts_by_cat[cat],
                    porcentaje=pct,
                )
            )

        return ResumenDia(
            fecha=_today_prefix(),
            total_pagado=total_pagado,
            total_pendiente=total_pendiente,
            conteo_pagados=len(pagados),
            conteo_pendientes=len(pendientes),
            conteo_apartados=len(apartados),
            por_categoria=por_categoria,
        )

    def _list_all_raw(self) -> list[CobroRecord]:
        if self._client is not None:
            try:
                docs = self._client.collection(self._collection_name).stream()
                return [CobroRecord.model_validate(doc.to_dict()) for doc in docs]
            except Exception as exc:
                logger.warning("Firestore stream failed (%s); falling back to memory.", exc)
                self._client = None
                self.backend_name = "memory"

        with self._lock:
            return list(self._memory.values())
