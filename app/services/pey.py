"""Pey CoDi API client, QR image rendering, and webhook signature verification."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import random
from dataclasses import dataclass
from typing import Any, Optional

import httpx
import qrcode

from app.config import Settings
from app.models import normalize_expiration


class PeyAPIError(Exception):
    """Structured error raised when Pey CoDi API rejects a request."""

    def __init__(
        self,
        status_code: int,
        error_type: str,
        message: str,
        request_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_type = error_type
        self.message = message
        self.request_id = request_id


@dataclass(frozen=True)
class PeyQRResult:
    """Normalized QR result returned by Pey."""

    codi_qr_id: str
    num_ref: str
    expiration: int
    qr_image_data_url: Optional[str]
    qr_raw: Optional[str]
    raw_response: dict[str, Any]


def generate_num_ref() -> str:
    """Generate a 5-digit numeric reference compatible with Banxico CoDi."""
    return f"{random.randint(10000, 99999)}"


def render_qr_data_url(payload: str) -> str:
    """Render a raw CoDi string as an inline PNG data URL."""
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _extract_qr_visual(data: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    """Extract QR data URL or render raw QR payload if Pey returns raw text."""
    for key in ("qrImage", "qr_image", "image", "dataUrl", "qrDataUrl", "qrCodeImage"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            trimmed = val.strip()
            if trimmed.startswith("data:image/"):
                return trimmed, None
            if trimmed.startswith("iVBORw0KGgo"):
                return f"data:image/png;base64,{trimmed}", None

    for key in ("qr", "qrCode", "qrString", "qrPayload", "payload", "codiString", "cadena"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            trimmed = val.strip()
            if trimmed.startswith("data:image/"):
                return trimmed, None
            return render_qr_data_url(trimmed), trimmed

    return None, None


class PeyClient:
    """Async client for Pey's production CoDi QR API."""

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._api_key = settings.pey_api_key
        self._base_url = settings.pey_api_base_url
        self._transport = transport

    async def create_codi_qr(
        self,
        amount: float,
        concept: str,
        expiration: int = 600,
        num_ref: Optional[str] = None,
    ) -> PeyQRResult:
        """Create a CoDi QR payment message via POST /codi/qr."""
        if not self._api_key:
            raise PeyAPIError(
                status_code=500,
                error_type="MISSING_API_KEY",
                message="Falta configurar PEY_API_KEY en el archivo .env",
            )

        normalized_exp = normalize_expiration(expiration)
        resolved_ref = num_ref or generate_num_ref()
        payload = {
            "amount": round(float(amount), 2),
            "concept": concept[:40],
            "expiration": normalized_exp,
            "numRef": resolved_ref,
        }

        async with httpx.AsyncClient(
            base_url=self._base_url,
            timeout=15.0,
            transport=self._transport,
        ) as client:
            response = await client.post(
                "/codi/qr",
                json=payload,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
            )

        try:
            body = response.json()
        except ValueError:
            body = {"raw": response.text}

        if response.status_code >= 400:
            err = body.get("error", {}) if isinstance(body, dict) else {}
            raise PeyAPIError(
                status_code=response.status_code,
                error_type=str(err.get("type") or "PEY_API_ERROR"),
                message=str(err.get("message") or response.text or "Error en API de Pey"),
                request_id=err.get("requestId"),
            )

        unwrapped = body.get("data", body) if isinstance(body, dict) else {}
        codi_qr_id = str(
            unwrapped.get("codiQrId")
            or unwrapped.get("id")
            or unwrapped.get("qrId")
            or ""
        )
        qr_image_data_url, qr_raw = _extract_qr_visual(unwrapped)
        if not qr_image_data_url and codi_qr_id:
            # Fallback QR if response only carried an identifier/url.
            fallback_url = unwrapped.get("url") or unwrapped.get("paymentUrl")
            if isinstance(fallback_url, str) and fallback_url.strip():
                qr_image_data_url = render_qr_data_url(fallback_url.strip())
                qr_raw = fallback_url.strip()

        return PeyQRResult(
            codi_qr_id=codi_qr_id,
            num_ref=str(unwrapped.get("numRef") or resolved_ref),
            expiration=normalized_exp,
            qr_image_data_url=qr_image_data_url,
            qr_raw=qr_raw,
            raw_response=body if isinstance(body, dict) else {"raw": body},
        )


def verify_webhook_signature(
    raw_body: bytes,
    signature_header: Optional[str],
    secret: str,
) -> bool:
    """Verify Pey's webhook-signature header using HMAC-SHA256.

    Supports formats such as:
    - "v1,<hex>"
    - "v1=<hex>"
    - "t=<timestamp>,v1=<hex>"
    """
    if not secret:
        return True
    if not signature_header:
        return False

    header = signature_header.strip()
    timestamp: Optional[str] = None
    candidates: list[str] = []

    for part in header.replace(";", ",").split(","):
        token = part.strip()
        if not token:
            continue
        if token.startswith("t="):
            timestamp = token[2:]
        elif token.startswith("v1="):
            candidates.append(token[3:])
        elif token != "v1" and all(c in "0123456789abcdefABCDEF" for c in token):
            candidates.append(token)

    if not candidates:
        return False

    raw_digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    for sig in candidates:
        if hmac.compare_digest(sig.lower(), raw_digest.lower()):
            return True
        if timestamp is not None:
            signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
            ts_digest = hmac.new(
                secret.encode("utf-8"), signed_payload, hashlib.sha256
            ).hexdigest()
            if hmac.compare_digest(sig.lower(), ts_digest.lower()):
                return True

    return False
