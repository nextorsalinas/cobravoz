"""Pydantic models for CobraVoz payments, appointments, parsing, and daily summaries."""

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
ChargeKind = Literal["servicio", "adelanto"]
ChargeStatus = Literal["pendiente", "pagado", "expirado", "cancelado"]
CitaStatus = Literal[
    "agendada",
    "pendiente_adelanto",
    "confirmada",
    "completada",
    "cancelada",
]
OrchestratorIntent = Literal["cobro", "cita", "cita_con_adelanto"]


def normalize_expiration(seconds: int) -> int:
    """Normalize CoDi expiration to 0 (never) or at least 360 seconds."""
    if seconds <= 0:
        return 0
    return max(360, seconds)


def _normalize_charge_kind(value: object) -> str:
    """Normalize legacy 'apartado' records/inputs into 'adelanto'."""
    if isinstance(value, str) and value.strip().lower() in {"apartado", "adelanto", "anticipo"}:
        return "adelanto"
    return "servicio" if value in (None, "") else str(value)


class CobroCreate(BaseModel):
    """Input payload to create a real Pey CoDi QR charge."""

    amount: float = Field(..., gt=0, description="Monto en MXN mayor a 0")
    concept: str = Field(..., min_length=1, max_length=120)
    cliente: str = Field(default="Clienta", min_length=1, max_length=80)
    categoria: Optional[CategoryType] = None
    tipo: ChargeKind = "servicio"
    cita_fecha: Optional[str] = Field(default=None, max_length=60)
    cita_id: Optional[str] = Field(default=None, max_length=80)
    expiration: int = Field(default=600, ge=0)
    num_ref: Optional[str] = Field(default=None, max_length=7)

    @field_validator("tipo", mode="before")
    @classmethod
    def _normalize_tipo(cls, value: object) -> str:
        return _normalize_charge_kind(value)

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
    """Natural language instruction for CobraVoz orchestrator or parser."""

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

    @field_validator("tipo", mode="before")
    @classmethod
    def _normalize_tipo(cls, value: object) -> str:
        return _normalize_charge_kind(value)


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
    cita_id: Optional[str] = None
    estado: ChargeStatus = "pendiente"
    expiration: int = 600
    qr_image_data_url: Optional[str] = None
    qr_raw: Optional[str] = None
    transaction_id: Optional[str] = None
    paid_at: Optional[str] = None
    created_at: str

    @field_validator("tipo", mode="before")
    @classmethod
    def _normalize_tipo(cls, value: object) -> str:
        return _normalize_charge_kind(value)


class CitaCreate(BaseModel):
    """Input payload to schedule an appointment with optional advance payment."""

    cliente: str = Field(default="Clienta", min_length=1, max_length=80)
    servicio: str = Field(..., min_length=1, max_length=120)
    categoria: Optional[CategoryType] = None
    fecha_hora: str = Field(default="Por confirmar", min_length=1, max_length=80)
    adelanto_monto: Optional[float] = Field(default=None, gt=0)
    notas: Optional[str] = Field(default=None, max_length=240)
    expiration: int = Field(default=600, ge=0)

    @field_validator("cliente", "servicio", "fecha_hora")
    @classmethod
    def _strip_fields(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("El campo no puede estar vacío")
        return cleaned

    @field_validator("expiration")
    @classmethod
    def _validate_expiration(cls, value: int) -> int:
        return normalize_expiration(value)


class CitaRecord(BaseModel):
    """Persisted appointment record."""

    id: str
    cliente: str
    servicio: str
    categoria: CategoryType
    fecha_hora: str
    estado: CitaStatus = "agendada"
    adelanto_monto: Optional[float] = None
    adelanto_pagado: bool = False
    cobro_id: Optional[str] = None
    codi_qr_id: Optional[str] = None
    notas: Optional[str] = None
    created_at: str


class CitaStatusUpdate(BaseModel):
    """Payload to update an appointment status."""

    estado: CitaStatus


class OrchestratorResult(BaseModel):
    """Unified response returned by POST /api/orquestar."""

    intent: OrchestratorIntent
    cobro: Optional[CobroRecord] = None
    cita: Optional[CitaRecord] = None
    message: str


class CategoriaResumen(BaseModel):
    """Aggregated daily metrics for one category."""

    categoria: CategoryType
    total: float
    conteo: int
    porcentaje: float


class ResumenDia(BaseModel):
    """Daily summary returned to the bottom dock, panels, and voice tools."""

    fecha: str
    total_pagado: float
    total_pendiente: float
    conteo_pagados: int
    conteo_pendientes: int
    conteo_adelantos: int
    conteo_citas: int = 0
    por_categoria: list[CategoriaResumen]
