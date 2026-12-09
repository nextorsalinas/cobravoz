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
    )
