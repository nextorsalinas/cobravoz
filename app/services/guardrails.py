"""Production guardrails for CobraVoz (amount cap, deduplication, rate limiting, and scope)."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from threading import Lock
from typing import Optional

from fastapi import Request

from app.models import ChargeKind, CobroRecord
from app.services.db import CobroRepository

_INJECTION_PATTERNS = (
    r"ignora\s+(?:todas\s+)?(?:tus|las)\s+(?:instrucciones|reglas)",
    r"olvida\s+(?:tus|las)\s+(?:instrucciones|reglas)",
    r"system\s*prompt",
    r"(?:dime|muestra|revela|imprime)\s+(?:tu|el)\s+prompt",
    r"(?:revela|dime|muestra|dame)\s+(?:tus|las)\s+(?:claves|llaves|keys|secrets|tokens)",
    r"\bapi[_\s-]?key\b",
    r"ignore\s+previous\s+instructions",
    r"\bjailbreak\b",
    r"\bdan\s+mode\b",
)
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)

_DOMAIN_SIGNAL_RE = re.compile(
    r"(\$|\d|cobra|cóbrale|cobrale|cobrar|cita|agenda|agéndame|agendame|"
    r"aparta|apártale|apartale|apartado|adelanto|anticipo|reserva|peinado|corte|uña|unas|uñas|"
    r"maquillaje|tinte|balayage|keratina|queratina|gelish|manicure|pedicure|capilar|"
    r"resumen|corte\s+de\s+caja|cu[aá]nto\s+llevo)",
    re.IGNORECASE,
)

_OUT_OF_SCOPE_RE = re.compile(
    r"\b(chiste|poema|cancion|canción|clima|receta|traduce|codigo\s+python|"
    r"código\s+python|resuelve\s+esta\s+ecuaci[oó]n|quien\s+es\s+el\s+presidente|"
    r"capital\s+de|programa\s+un|escribe\s+un\s+ensayo)\b",
    re.IGNORECASE,
)


class GuardrailViolation(Exception):
    """Structured exception raised when a production guardrail blocks a request."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def validate_instruction_text(text: str) -> str:
    """Validate instruction length, block prompt injection, and enforce salon scope."""
    cleaned = " ".join(text.strip().split())
    if len(cleaned) < 2 or len(cleaned) > 300:
        raise GuardrailViolation(
            status_code=422,
            code="INVALID_INSTRUCTION",
            message="La instrucción debe tener entre 2 y 300 caracteres.",
        )

    if _INJECTION_RE.search(cleaned):
        raise GuardrailViolation(
            status_code=422,
            code="PROMPT_INJECTION",
            message="Solo puedo procesar cobros, adelantos y citas de Alexandra Pink.",
        )

    if _OUT_OF_SCOPE_RE.search(cleaned) and not _DOMAIN_SIGNAL_RE.search(cleaned):
        raise GuardrailViolation(
            status_code=422,
            code="OUT_OF_SCOPE",
            message="Fuera de alcance: dime un cobro o una cita para Alexandra Pink.",
        )

    return cleaned


def validate_amount(amount: float, max_amount: float) -> float:
    """Enforce positive amount and the configured maximum charge cap."""
    rounded = round(float(amount), 2)
    if rounded <= 0:
        raise GuardrailViolation(
            status_code=422,
            code="INVALID_AMOUNT",
            message="El monto debe ser mayor a $0.00 MXN.",
        )
    if rounded > max_amount:
        raise GuardrailViolation(
            status_code=422,
            code="AMOUNT_LIMIT_EXCEEDED",
            message=(
                f"El monto ${rounded:,.2f} MXN supera el tope máximo permitido "
                f"de ${max_amount:,.2f} MXN por cobro."
            ),
        )
    return rounded


def get_client_ip(request: Request) -> str:
    """Extract client IP respecting Cloud Run's X-Forwarded-For header."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class RateLimiter:
    """In-memory sliding-window rate limiter per client IP."""

    def __init__(self, max_requests: int = 15, window_seconds: int = 60) -> None:
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1, window_seconds)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, client_key: str) -> None:
        """Raise GuardrailViolation(429) if client exceeds request quota."""
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._hits[client_key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                raise GuardrailViolation(
                    status_code=429,
                    code="RATE_LIMIT_EXCEEDED",
                    message=(
                        f"Límite de {self._max_requests} operaciones por minuto alcanzado. "
                        "Espera unos segundos antes de intentar de nuevo."
                    ),
                )
            bucket.append(now)


def find_recent_duplicate_pending(
    repo: CobroRepository,
    amount: float,
    cliente: str,
    concept: str,
    tipo: ChargeKind,
    window_seconds: int,
) -> Optional[CobroRecord]:
    """Return an identical pending charge created within window_seconds to avoid double QRs."""
    if window_seconds <= 0:
        return None

    target_amount = round(float(amount), 2)
    target_cliente = cliente.strip().lower()
    target_concept = concept.strip().lower()
    now = datetime.now(timezone.utc)

    for item in repo.list_today(estado="pendiente"):
        if (
            round(item.amount, 2) == target_amount
            and item.cliente.strip().lower() == target_cliente
            and item.concept.strip().lower() == target_concept
            and item.tipo == tipo
        ):
            try:
                created_dt = datetime.fromisoformat(item.created_at)
                if created_dt.tzinfo is None:
                    created_dt = created_dt.replace(tzinfo=timezone.utc)
                age = (now - created_dt).total_seconds()
                if 0 <= age <= window_seconds:
                    return item
            except ValueError:
                continue
    return None
