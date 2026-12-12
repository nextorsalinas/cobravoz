"""Application configuration and domain constants."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

CATEGORIES: tuple[str, ...] = (
    "Peinados",
    "Cortes",
    "Uñas",
    "Maquillaje",
    "Servicio capilar",
    "Otros",
)


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    pey_api_key: str
    pey_api_base_url: str
    pey_webhook_secret: str
    gemini_api_key: str
    gemini_live_model: str
    gemini_text_model: str
    gcp_project_id: str
    firestore_collection: str
    firestore_citas_collection: str = "citas"
    gemini_use_vertexai: bool = False
    gcp_location: str = "us-central1"
    max_charge_amount: float = 2000.0
    rate_limit_per_minute: int = 15
    dedup_window_seconds: int = 30

    @property
    def gemini_configured(self) -> bool:
        """Return True when Gemini API key or Vertex AI ADC config is available."""
        return bool(self.gemini_api_key) or (self.gemini_use_vertexai and bool(self.gcp_project_id))


def build_genai_client(settings: Settings):
    """Create a Google GenAI client using Vertex AI ADC or an API key."""
    from google import genai
    from google.genai import types

    if settings.gemini_use_vertexai and settings.gcp_project_id:
        return genai.Client(
            vertexai=True,
            project=settings.gcp_project_id,
            location=settings.gcp_location,
            # Strip trailing slash so google-genai does not build //ws/... (HTTP 404).
            http_options=types.HttpOptions(
                base_url=f"https://{settings.gcp_location}-aiplatform.googleapis.com",
            ),
        )
    return genai.Client(api_key=settings.gemini_api_key)


def get_settings() -> Settings:
    """Return a fresh Settings snapshot from environment variables."""
    return Settings(
        pey_api_key=os.getenv("PEY_API_KEY", "").strip(),
        pey_api_base_url=os.getenv("PEY_API_BASE_URL", "https://api.pey.mx").strip().rstrip("/"),
        pey_webhook_secret=os.getenv("PEY_WEBHOOK_SECRET", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_live_model=os.getenv(
            "GEMINI_LIVE_MODEL",
            "gemini-2.5-flash-native-audio-preview-12-2025",
        ).strip(),
        gemini_text_model=os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash").strip(),
        gcp_project_id=os.getenv("GCP_PROJECT_ID", "").strip(),
        firestore_collection=os.getenv("FIRESTORE_COLLECTION", "cobros").strip() or "cobros",
        firestore_citas_collection=os.getenv("FIRESTORE_CITAS_COLLECTION", "citas").strip() or "citas",
        gemini_use_vertexai=os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in {"1", "true", "yes"},
        gcp_location=os.getenv("GCP_LOCATION", "us-central1").strip() or "us-central1",
        max_charge_amount=float(os.getenv("MAX_CHARGE_AMOUNT", "2000").strip() or "2000"),
        rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", "15").strip() or "15"),
        dedup_window_seconds=int(os.getenv("DEDUP_WINDOW_SECONDS", "30").strip() or "30"),
    )
