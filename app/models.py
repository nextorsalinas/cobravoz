"""Pydantic models for CobraVoz payments, parsing, and daily summaries."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

CategoryType = Literal[
    "Peinados",
    "Cortes",
    "Uñas",
    "Maquillaje",
    "Servicio capilar",
    "Otros",
]
ChargeKind = Literal["servicio", "apartado"]
ChargeStatus = Literal["pendiente", "pagado", "expirado", "cancelado"]


def normalize_expiration(seconds: int) -> int:
    """Normalize CoDi expiration to 0 (never) or at least 360 seconds."""
    if seconds <= 0:
        return 0
    return max(360, seconds)


class CobroCreate(BaseModel):
    """Input payload to create a real Pey CoDi QR charge."""

    amount: float = Field(..., gt=0, description="Monto en MXN mayor a 0")
    concept: str = Field(..., min_length=1, max_length=120)
    cliente: str = Field(default="Clienta", min_length=1, max_length=80)
    categoria: Optional[CategoryType] = None
    tipo: ChargeKind = "servicio"
    cita_fecha: Optional[str] = Field(default=None, max_length=60)
    expiration: int = Field(default=600, ge=0)
    num_ref: Optional[str] = Field(default=None, max_length=7)

    @field_validator("concept", "cliente")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El campo no puede estar vacío")
        return cleaned

    @field_validator("expiration")
    @classmethod
    def _validate_expiration(cls, value: int) -> int:
        return normalize_expiration(value)

    @field_validator("num_ref")
    @classmethod
    def _validate_num_ref(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        digits = "".join(ch for ch in value if ch.isdigit())
        if not digits:
            raise ValueError("num_ref debe contener dígitos numéricos")
        return digits[:7].zfill(5)


class CobroTextRequest(BaseModel):
    """Natural language instruction to parse and create a CoDi charge."""

    text: str = Field(..., min_length=2, max_length=300)
    expiration: int = Field(default=600, ge=0)


class ParsedCobro(BaseModel):
    """Structured charge extracted from voice or text."""

    amount: float = Field(..., gt=0)
    concept: str
    cliente: str = "Clienta"
    categoria: CategoryType = "Otros"
    tipo: ChargeKind = "servicio"
    cita_fecha: Optional[str] = None
    parser_source: Literal["gemini", "rules"] = "rules"


class CobroRecord(BaseModel):
    """Persisted charge record."""

    id: str
    codi_qr_id: str
    num_ref: str
    amount: float
    concept: str
    cliente: str
    categoria: CategoryType
    tipo: ChargeKind
    cita_fecha: Optional[str] = None
    estado: ChargeStatus = "pendiente"
    expiration: int = 600
    qr_image_data_url: Optional[str] = None
    qr_raw: Optional[str] = None
    transaction_id: Optional[str] = None
    paid_at: Optional[str] = None
    created_at: str


class CategoriaResumen(BaseModel):
    """Aggregated daily metrics for one category."""

    categoria: CategoryType
    total: float
    conteo: int
    porcentaje: float


class ResumenDia(BaseModel):
    """Daily summary returned to the bottom dock and voice tools."""

    fecha: str
    total_pagado: float
    total_pendiente: float
    conteo_pagados: int
    conteo_pendientes: int
    conteo_apartados: int
    por_categoria: list[CategoriaResumen]
