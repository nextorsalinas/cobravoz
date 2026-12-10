"""Repository for CobraVoz charges and appointments backed by Cloud Firestore with in-memory fallback."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Optional

from app.config import CATEGORIES, Settings
from app.models import (
    CategoriaResumen,
    ChargeStatus,
    CitaRecord,
    CitaStatus,
    CobroRecord,
    ResumenDia,
)

logger = logging.getLogger(__name__)
ACTIVE_CITA_STATUSES = {"agendada", "pendiente_adelanto", "confirmada"}


def _today_prefix() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


class CobroRepository:
    """Persists and aggregates charges and appointments in Cloud Firestore or memory."""

    def __init__(self, settings: Settings, force_memory: bool = False) -> None:
        self._collection_name = settings.firestore_collection
        self._citas_collection_name = settings.firestore_citas_collection
        self._lock = Lock()
        self._memory: dict[str, CobroRecord] = {}
        self._memory_citas: dict[str, CitaRecord] = {}
        self._client: Any = None
        self.backend_name = "memory"

        if not force_memory and settings.gcp_project_id:
            try:
                from google.cloud import firestore  # type: ignore

                self._client = firestore.Client(project=settings.gcp_project_id)
                self.backend_name = "firestore"
                logger.info(
                    "CobroRepository initialized with Firestore project=%s cobros=%s citas=%s",
                    settings.gcp_project_id,
                    self._collection_name,
                    self._citas_collection_name,
                )
            except Exception as exc:
                logger.warning(
                    "Firestore unavailable (%s); using in-memory repository.",
                    exc,
                )

    def _fallback_to_memory(self, action: str, exc: Exception) -> None:
        logger.warning("Firestore %s failed (%s); falling back to memory.", action, exc)
        self._client = None
        self.backend_name = "memory"

    # ------------------------------------------------------------------
    # Cobros
    # ------------------------------------------------------------------

    def create_cobro(self, record: CobroRecord) -> CobroRecord:
        """Store a new charge record."""
        if self._client is not None:
            try:
                self._client.collection(self._collection_name).document(record.id).set(
                    record.model_dump()
                )
                return record
            except Exception as exc:
                self._fallback_to_memory("write cobro", exc)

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
                self._fallback_to_memory("read cobro", exc)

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
                self._fallback_to_memory("query cobro", exc)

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
                self._fallback_to_memory("update cobro", exc)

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

    # ------------------------------------------------------------------
    # Citas
    # ------------------------------------------------------------------

    def create_cita(self, record: CitaRecord) -> CitaRecord:
        """Store a new appointment record."""
        if self._client is not None:
            try:
                self._client.collection(self._citas_collection_name).document(record.id).set(
                    record.model_dump()
                )
                return record
            except Exception as exc:
                self._fallback_to_memory("write cita", exc)

        with self._lock:
            self._memory_citas[record.id] = record
        return record

    def get_cita(self, cita_id: str) -> Optional[CitaRecord]:
        """Retrieve an appointment by its ID."""
        if self._client is not None:
            try:
                snap = self._client.collection(self._citas_collection_name).document(cita_id).get()
                if snap.exists:
                    return CitaRecord.model_validate(snap.to_dict())
                return None
            except Exception as exc:
                self._fallback_to_memory("read cita", exc)

        with self._lock:
            return self._memory_citas.get(cita_id)

    def find_cita_by_codi_qr_id(self, codi_qr_id: str) -> Optional[CitaRecord]:
        """Look up an appointment linked to a CoDi QR ID."""
        if self._client is not None:
            try:
                docs = (
                    self._client.collection(self._citas_collection_name)
                    .where("codi_qr_id", "==", codi_qr_id)
                    .limit(1)
                    .stream()
                )
                for doc in docs:
                    return CitaRecord.model_validate(doc.to_dict())
                return None
            except Exception as exc:
                self._fallback_to_memory("query cita", exc)

        with self._lock:
            for item in self._memory_citas.values():
                if item.codi_qr_id == codi_qr_id:
                    return item
        return None

    def list_citas(self, estado: Optional[str] = None) -> list[CitaRecord]:
        """List appointments sorted newest first."""
        items = self._list_all_citas_raw()
        filtered = [item for item in items if estado is None or item.estado == estado]
        filtered.sort(key=lambda item: item.created_at, reverse=True)
        return filtered

    def update_cita_status(
        self,
        cita_id: str,
        estado: CitaStatus,
        adelanto_pagado: Optional[bool] = None,
    ) -> Optional[CitaRecord]:
        """Update an appointment status and optional advance-payment flag."""
        current = self.get_cita(cita_id)
        if current is None:
            return None

        updated = current.model_copy(
            update={
                "estado": estado,
                "adelanto_pagado": (
                    current.adelanto_pagado if adelanto_pagado is None else adelanto_pagado
                ),
            }
        )
        if self._client is not None:
            try:
                self._client.collection(self._citas_collection_name).document(cita_id).set(
                    updated.model_dump()
                )
                return updated
            except Exception as exc:
                self._fallback_to_memory("update cita", exc)

        with self._lock:
            self._memory_citas[cita_id] = updated
        return updated

    def confirm_cita_by_qr_id(self, codi_qr_id: str) -> Optional[CitaRecord]:
        """Confirm an appointment automatically when its advance QR is paid."""
        cita = self.find_cita_by_codi_qr_id(codi_qr_id)
        if cita is None:
            return None
        return self.update_cita_status(cita.id, estado="confirmada", adelanto_pagado=True)

    # ------------------------------------------------------------------
    # Aggregation
    # ------------------------------------------------------------------

    def get_resumen_dia(self) -> ResumenDia:
        """Compute daily totals, category breakdown, and active counts."""
        today_records = self.list_today()
        pagados = [r for r in today_records if r.estado == "pagado"]
        pendientes = [r for r in today_records if r.estado == "pendiente"]
        adelantos = [r for r in today_records if r.tipo == "adelanto" and r.estado != "cancelado"]
        citas_activas = [c for c in self.list_citas() if c.estado in ACTIVE_CITA_STATUSES]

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
            conteo_adelantos=len(adelantos),
            conteo_citas=len(citas_activas),
            por_categoria=por_categoria,
        )

    def _list_all_raw(self) -> list[CobroRecord]:
        if self._client is not None:
            try:
                docs = self._client.collection(self._collection_name).stream()
                return [CobroRecord.model_validate(doc.to_dict()) for doc in docs]
            except Exception as exc:
                self._fallback_to_memory("stream cobros", exc)

        with self._lock:
            return list(self._memory.values())

    def _list_all_citas_raw(self) -> list[CitaRecord]:
        if self._client is not None:
            try:
                docs = self._client.collection(self._citas_collection_name).stream()
                return [CitaRecord.model_validate(doc.to_dict()) for doc in docs]
            except Exception as exc:
                self._fallback_to_memory("stream citas", exc)

        with self._lock:
            return list(self._memory_citas.values())
