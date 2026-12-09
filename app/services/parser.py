"""Natural language charge parser and salon category classifier."""

from __future__ import annotations

import json
import logging
import re
from typing import Optional

from app.config import CATEGORIES, Settings
from app.models import CategoryType, ChargeKind, ParsedCobro

logger = logging.getLogger(__name__)

CATEGORY_KEYWORDS: tuple[tuple[CategoryType, tuple[str, ...]], ...] = (
    (
        "Peinados",
        (
            "peinado",
            "peinados",
            "alaciado",
            "planchado",
            "ondulado",
            "ondas",
            "recogido",
            "chongo",
            "brushing",
            "cepillado",
            "novia",
            "xv",
        ),
    ),
    (
        "Cortes",
        (
            "corte",
            "cortes",
            "despunte",
            "fleco",
            "capas",
            "rebaje",
            "caballero",
            "niño",
            "dama",
        ),
    ),
    (
        "Uñas",
        (
            "uña",
            "uñas",
            "unas",
            "manicure",
            "manicura",
            "pedicure",
            "pedicura",
            "gelish",
            "acrilico",
            "acrílico",
            "polygel",
            "retiro",
            "esmaltado",
        ),
    ),
    (
        "Maquillaje",
        (
            "maquillaje",
            "maquillage",
            "makeup",
            "pestaña",
            "pestañas",
            "ceja",
            "cejas",
            "laminado",
            "social",
        ),
    ),
    (
        "Servicio capilar",
        (
            "tinte",
            "color",
            "balayage",
            "mechas",
            "luces",
            "rayitos",
            "keratina",
            "queratina",
            "botox",
            "alisado",
            "hidratacion",
            "hidratación",
            "tratamiento",
            "decoloracion",
            "decoloración",
            "retoque",
            "ampolleta",
            "capilar",
        ),
    ),
)

_AMOUNT_RE = re.compile(r"\$?\s*(\d{1,6}(?:[.,]\d{1,2})?)")
_CLIENT_RE = re.compile(
    r"\ba\s+([A-ZÁÉÍÓÚÑa-záéíóúñ]+"
    r"(?:\s+(?!por\b|de\b|para\b|el\b|en\b)[A-ZÁÉÍÓÚÑa-záéíóúñ]+)?)"
    r"(?=\s+(?:por|de|para|el|en|$))",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"(?:para\s+(?:el\s+)?|el\s+)"
    r"(lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo|"
    r"mañana|hoy|\d{1,2}\s+de\s+[a-záéíóú]+|\d{1,2}/\d{1,2})",
    re.IGNORECASE,
)
_CONCEPT_POR_RE = re.compile(r"\bpor\s+(.+)$", re.IGNORECASE)


def classify_category(text: str) -> CategoryType:
    """Classify Spanish salon service text into one of the confirmed categories."""
    lowered = text.lower()
    for category, keywords in CATEGORY_KEYWORDS:
        if any(re.search(rf"\b{re.escape(kw)}\b", lowered) for kw in keywords):
            return category
    return "Otros"


def parse_with_rules(text: str) -> ParsedCobro:
    """Deterministic Spanish parser for voice/text salon charge commands."""
    cleaned = " ".join(text.strip().split())
    amount_match = _AMOUNT_RE.search(cleaned)
    if not amount_match:
        raise ValueError("No se encontró un monto válido en la instrucción.")

    raw_amount = amount_match.group(1).replace(",", ".")
    amount = round(float(raw_amount), 2)
    if amount <= 0:
        raise ValueError("El monto debe ser mayor a 0.")

    lowered = cleaned.lower()
    tipo: ChargeKind = "apartado" if "apartado" in lowered or "aparta" in lowered else "servicio"

    date_match = _DATE_RE.search(cleaned)
    cita_fecha = date_match.group(1).strip() if date_match else None

    # Extract client before removing "para <fecha>" or "por <concepto>".
    client_match = _CLIENT_RE.search(cleaned)
    cliente = client_match.group(1).strip().title() if client_match else "Clienta"

    concept = ""
    por_match = _CONCEPT_POR_RE.search(cleaned)
    if por_match:
        concept = por_match.group(1).strip()
        if date_match and concept.lower().endswith(date_match.group(0).lower()):
            concept = concept[: -len(date_match.group(0))].strip()

    if not concept:
        # Derive concept from remaining meaningful words.
        residual = cleaned
        residual = _AMOUNT_RE.sub("", residual, count=1)
        if client_match:
            residual = residual.replace(client_match.group(0), "", 1)
        if date_match:
            residual = residual.replace(date_match.group(0), "", 1)
        residual = re.sub(
            r"\b(cobra|cóbrale|cobrale|cobrar|pesos|mxn|de|por|para)\b",
            " ",
            residual,
            flags=re.IGNORECASE,
        )
        concept = " ".join(residual.split()).strip(" .,-")

    if not concept:
        concept = "Apartado de cita" if tipo == "apartado" else "Servicio de estética"
    elif tipo == "apartado" and "apartado" not in concept.lower():
        concept = f"Apartado: {concept}"

    concept = concept[:1].upper() + concept[1:]
    categoria = classify_category(f"{concept} {cleaned}")

    return ParsedCobro(
        amount=amount,
        concept=concept[:120],
        cliente=cliente[:80],
        categoria=categoria,
        tipo=tipo,
        cita_fecha=cita_fecha,
        parser_source="rules",
    )


async def parse_charge_instruction(text: str, settings: Settings) -> ParsedCobro:
    """Parse natural language charge text using Gemini if configured, else rules."""
    if not settings.gemini_api_key:
        return parse_with_rules(text)

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)
        prompt = (
            "Extrae los datos de un cobro en una estética mexicana a partir de esta frase.\n"
            f"Categorías permitidas (usa exactamente una): {', '.join(CATEGORIES)}.\n"
            "- Si menciona apartado o anticipo de cita, tipo='apartado'; si no, tipo='servicio'.\n"
            "- Si no dice nombre de clienta, usa 'Clienta'.\n"
            "- Responde solo JSON con las llaves: amount (number), cliente (string), "
            "concept (string), categoria (string), tipo ('servicio'|'apartado'), "
            "cita_fecha (string|null).\n"
            f"Frase: {text}"
        )
        response = await client.aio.models.generate_content(
            model=settings.gemini_text_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        raw_json = (response.text or "").strip()
        data = json.loads(raw_json)
        categoria = data.get("categoria")
        if categoria not in CATEGORIES:
            categoria = classify_category(f"{data.get('concept', '')} {text}")

        tipo: ChargeKind = "apartado" if data.get("tipo") == "apartado" else "servicio"
        return ParsedCobro(
            amount=round(float(data["amount"]), 2),
            concept=str(data.get("concept") or "Servicio de estética").strip()[:120],
            cliente=str(data.get("cliente") or "Clienta").strip()[:80],
            categoria=categoria,
            tipo=tipo,
            cita_fecha=data.get("cita_fecha"),
            parser_source="gemini",
        )
    except Exception as exc:
        logger.warning("Gemini text parser fallback to rules (%s)", exc)
        return parse_with_rules(text)
