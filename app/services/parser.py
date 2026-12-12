"""Natural language parser, orchestrator intent classifier, and salon category mapper."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Optional

from app.config import CATEGORIES, Settings, build_genai_client
from app.models import CategoryType, ChargeKind, OrchestratorIntent, ParsedCobro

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

_AMOUNT_RE = re.compile(r"\$\s*(\d{1,6}(?:[.,]\d{1,2})?)|\b(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:pesos|mxn)?\b", re.IGNORECASE)
_STRICT_AMOUNT_RE = re.compile(
    r"\$\s*(\d{1,6}(?:[.,]\d{1,2})?)"
    r"|\b(\d{1,6}(?:[.,]\d{1,2})?)\s+(?:pesos|mxn|de\s+(?:adelanto|apartado|anticipo))"
    r"|\b(?:cobra|cóbrale|cobrale|cobrar|adelanto\s+de|apartado\s+de|anticipo\s+de|con)\s+\$?\s*(\d{1,6}(?:[.,]\d{1,2})?)(?!\s*(?:am|pm|a\.m\.|p\.m\.|hrs|horas|:|\s*de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)))",
    re.IGNORECASE,
)
_CLIENT_RE = re.compile(
    r"\ba\s+([A-ZÁÉÍÓÚÑa-záéíóúñ]+"
    r"(?:\s+(?!por\b|de\b|para\b|el\b|en\b|con\b|este\b|mañana\b|hoy\b)[A-ZÁÉÍÓÚÑa-záéíóúñ]+)?)"
    r"(?=\s+(?:por|de|para|el|en|con|este|mañana|hoy|$))",
    re.IGNORECASE,
)
_DATE_TIME_RE = re.compile(
    r"(?:(?:para\s+(?:el\s+)?|el\s+))?"
    r"\b(lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo|"
    r"mañana|hoy|\d{1,2}\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
    r"septiembre|octubre|noviembre|diciembre)|\d{1,2}/\d{1,2})"
    r"(?:\s+(?:a\s+las\s+)?(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.|hrs|horas)?))?",
    re.IGNORECASE,
)
_CONCEPT_POR_PARA_RE = re.compile(
    r"\b(?:por|para)\s+([a-záéíóúñ\s]+?)(?=\s+(?:con|el|mañana|hoy|para|a\s+las|$))",
    re.IGNORECASE,
)
_CITA_KEYWORDS_RE = re.compile(
    r"\b(cita|agenda|agendar|agéndame|agendame|ponle\s+cita|apártale|apartale|reserva|reservar)\b",
    re.IGNORECASE,
)
_ADELANTO_KEYWORDS_RE = re.compile(r"\b(adelanto|apartado|aparta|anticipo)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedOrchestration:
    """Structured result from CobraVoz unified orchestrator parser."""

    intent: OrchestratorIntent
    cliente: str
    concept: str
    categoria: CategoryType
    tipo: ChargeKind
    amount: Optional[float] = None
    fecha_hora: Optional[str] = None
    parser_source: str = "rules"


def classify_category(text: str) -> CategoryType:
    """Classify Spanish salon service text into one of the confirmed categories."""
    lowered = text.lower()
    for category, keywords in CATEGORY_KEYWORDS:
        if any(re.search(rf"\b{re.escape(kw)}\b", lowered) for kw in keywords):
            return category
    return "Otros"


def _extract_amount(text: str) -> Optional[float]:
    if re.search(r"(?:^|\s)-\s*\$?\s*\d", text):
        raise ValueError("El monto debe ser mayor a 0.")

    match = _STRICT_AMOUNT_RE.search(text)
    if match:
        raw = next((g for g in match.groups() if g is not None), None)
        if raw:
            val = round(float(raw.replace(",", ".")), 2)
            return val if val > 0 else None

    # Fallback when user omits '$' in a pure charge phrase (e.g., "Cobra 250 a Ana por tinte").
    if not _CITA_KEYWORDS_RE.search(text):
        plain = re.search(r"\b(\d{1,6}(?:[.,]\d{1,2})?)\b", text)
        if plain:
            val = round(float(plain.group(1).replace(",", ".")), 2)
            return val if val > 0 else None
    return None


def _extract_fecha_hora(text: str) -> Optional[str]:
    match = _DATE_TIME_RE.search(text)
    if not match:
        return None
    day_part = match.group(1).strip()
    time_part = match.group(2).strip() if match.group(2) else ""
    if time_part:
        return f"{day_part} {time_part}".strip()
    return day_part


def parse_with_rules(text: str) -> ParsedCobro:
    """Deterministic Spanish parser for voice/text salon charge commands."""
    cleaned = " ".join(text.strip().split())
    amount = _extract_amount(cleaned)
    if amount is None or amount <= 0:
        raise ValueError("No se encontró un monto válido en la instrucción.")

    tipo: ChargeKind = "adelanto" if _ADELANTO_KEYWORDS_RE.search(cleaned) else "servicio"
    fecha_hora = _extract_fecha_hora(cleaned)
    client_match = _CLIENT_RE.search(cleaned)
    cliente = client_match.group(1).strip().title() if client_match else "Clienta"

    concept = ""
    por_match = re.search(r"\b(?:por|de)\s+(?!(?:adelanto|apartado|anticipo)\b)(.+)$", cleaned, re.IGNORECASE)
    if por_match:
        concept = por_match.group(1).strip()
        if fecha_hora:
            concept = re.sub(re.escape(fecha_hora), "", concept, flags=re.IGNORECASE).strip()

    if not concept:
        residual = _STRICT_AMOUNT_RE.sub("", cleaned, count=1)
        residual = re.sub(r"\b\d{1,6}(?:[.,]\d{1,2})?\b", "", residual, count=1)
        if client_match:
            residual = residual.replace(client_match.group(0), "", 1)
        if fecha_hora:
            residual = re.sub(rf"(?:para\s+(?:el\s+)?|el\s+)?{re.escape(fecha_hora)}", "", residual, flags=re.IGNORECASE)
        residual = re.sub(
            r"\b(cobra|cóbrale|cobrale|cobrar|pesos|mxn|de|por|para|con)\b",
            " ",
            residual,
            flags=re.IGNORECASE,
        )
        concept = " ".join(residual.split()).strip(" .,-")

    if not concept:
        concept = "Adelanto de cita" if tipo == "adelanto" else "Servicio de estética"
    elif tipo == "adelanto" and not _ADELANTO_KEYWORDS_RE.search(concept):
        concept = f"Adelanto: {concept}"

    concept = concept[:1].upper() + concept[1:]
    categoria = classify_category(f"{concept} {cleaned}")

    return ParsedCobro(
        amount=amount,
        concept=concept[:120],
        cliente=cliente[:80],
        categoria=categoria,
        tipo=tipo,
        cita_fecha=fecha_hora,
        parser_source="rules",
    )


def parse_orchestrator_with_rules(text: str) -> ParsedOrchestration:
    """Parse whether the instruction is a charge, an appointment, or both."""
    cleaned = " ".join(text.strip().split())
    has_cita = bool(_CITA_KEYWORDS_RE.search(cleaned))
    amount = _extract_amount(cleaned)

    if not has_cita:
        parsed_cobro = parse_with_rules(cleaned)
        return ParsedOrchestration(
            intent="cobro",
            cliente=parsed_cobro.cliente,
            concept=parsed_cobro.concept,
            categoria=parsed_cobro.categoria,
            tipo=parsed_cobro.tipo,
            amount=parsed_cobro.amount,
            fecha_hora=parsed_cobro.cita_fecha,
            parser_source="rules",
        )

    client_match = _CLIENT_RE.search(cleaned)
    cliente = client_match.group(1).strip().title() if client_match else "Clienta"
    fecha_hora = _extract_fecha_hora(cleaned) or "Por confirmar"

    servicio = ""
    por_match = re.search(
        r"\bpor\s+(.+?)(?=\s+(?:con|el|para|mañana|hoy|$))",
        cleaned,
        re.IGNORECASE,
    )
    if por_match:
        servicio = por_match.group(1).strip()
    else:
        para_match = _CONCEPT_POR_PARA_RE.search(cleaned)
        if para_match:
            candidate = para_match.group(1).strip()
            if candidate and not _DATE_TIME_RE.fullmatch(candidate):
                servicio = candidate

    if not servicio:
        residual = _CITA_KEYWORDS_RE.sub("", cleaned)
        residual = _STRICT_AMOUNT_RE.sub("", residual)
        if client_match:
            residual = residual.replace(client_match.group(0), "", 1)
        if fecha_hora != "Por confirmar":
            residual = re.sub(
                rf"(?:para\s+(?:el\s+)?|el\s+)?{re.escape(fecha_hora)}",
                "",
                residual,
                flags=re.IGNORECASE,
            )
        residual = _ADELANTO_KEYWORDS_RE.sub("", residual)
        residual = re.sub(
            r"\b(cobra|cóbrale|cobrale|cobrar|pesos|mxn|de|por|para|con|a\s+las)\b",
            " ",
            residual,
            flags=re.IGNORECASE,
        )
        servicio = " ".join(residual.split()).strip(" .,-")

    if not servicio:
        servicio = "Servicio de estética"
    servicio = servicio[:1].upper() + servicio[1:]
    categoria = classify_category(f"{servicio} {cleaned}")

    if amount is not None and amount > 0:
        return ParsedOrchestration(
            intent="cita_con_adelanto",
            cliente=cliente[:80],
            concept=servicio[:120],
            categoria=categoria,
            tipo="adelanto",
            amount=amount,
            fecha_hora=fecha_hora[:80],
            parser_source="rules",
        )

    return ParsedOrchestration(
        intent="cita",
        cliente=cliente[:80],
        concept=servicio[:120],
        categoria=categoria,
        tipo="servicio",
        amount=None,
        fecha_hora=fecha_hora[:80],
        parser_source="rules",
    )


async def parse_charge_instruction(text: str, settings: Settings) -> ParsedCobro:
    """Parse natural language charge text using Gemini if configured, else rules."""
    if not settings.gemini_configured:
        return parse_with_rules(text)

    try:
        from google.genai import types

        client = build_genai_client(settings)
        prompt = (
            "Extrae los datos de un cobro en una estética mexicana (Alexandra Pink) a partir de esta frase.\n"
            f"Categorías permitidas (usa exactamente una): {', '.join(CATEGORIES)}.\n"
            "- Si menciona adelanto, apartado o anticipo de cita, tipo='adelanto'; si no, tipo='servicio'.\n"
            "- Si no dice nombre de clienta, usa 'Clienta'.\n"
            "- Responde solo JSON con las llaves: amount (number), cliente (string), "
            "concept (string), categoria (string), tipo ('servicio'|'adelanto'), "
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

        tipo: ChargeKind = (
            "adelanto"
            if str(data.get("tipo", "")).lower() in {"adelanto", "apartado", "anticipo"}
            else "servicio"
        )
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


async def parse_orchestrator_instruction(
    text: str, settings: Settings
) -> ParsedOrchestration:
    """Classify and parse a unified CobraVoz orchestrator command."""
    if not settings.gemini_configured:
        return parse_orchestrator_with_rules(text)

    try:
        from google.genai import types

        client = build_genai_client(settings)
        prompt = (
            "Eres el orquestador de la estética Alexandra Pink (CobraVoz).\n"
            "Clasifica la frase en uno de estos 3 intents exactos:\n"
            "- 'cobro': cobrar un servicio o un adelanto sin pedir agendar cita.\n"
            "- 'cita': agendar/reservar cita SIN mencionar monto de adelanto.\n"
            "- 'cita_con_adelanto': agendar cita Y generar cobro de adelanto/apartado.\n"
            f"Categorías permitidas (usa exactamente una): {', '.join(CATEGORIES)}.\n"
            "Responde SOLO JSON con: intent, cliente, concept (nombre corto del servicio), "
            "categoria, tipo ('servicio'|'adelanto'), amount (number|null), fecha_hora (string|null).\n"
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
        data = json.loads((response.text or "").strip())
        raw_intent = str(data.get("intent") or "cobro")
        intent: OrchestratorIntent = (
            raw_intent if raw_intent in {"cobro", "cita", "cita_con_adelanto"} else "cobro"
        )
        concept = str(data.get("concept") or "Servicio de estética").strip()[:120]
        categoria = data.get("categoria")
        if categoria not in CATEGORIES:
            categoria = classify_category(f"{concept} {text}")

        raw_amount = data.get("amount")
        amount = round(float(raw_amount), 2) if raw_amount not in (None, "", 0) else None
        if intent == "cita_con_adelanto" and (amount is None or amount <= 0):
            intent = "cita"
        if intent == "cobro" and (amount is None or amount <= 0):
            raise ValueError("Cobro sin monto")

        tipo: ChargeKind = (
            "adelanto"
            if intent == "cita_con_adelanto"
            or str(data.get("tipo", "")).lower() in {"adelanto", "apartado", "anticipo"}
            else "servicio"
        )
        return ParsedOrchestration(
            intent=intent,
            cliente=str(data.get("cliente") or "Clienta").strip()[:80],
            concept=concept,
            categoria=categoria,  # type: ignore[arg-type]
            tipo=tipo,
            amount=amount,
            fecha_hora=(str(data.get("fecha_hora")).strip()[:80] if data.get("fecha_hora") else None),
            parser_source="gemini",
        )
    except Exception as exc:
        logger.warning("Gemini orchestrator fallback to rules (%s)", exc)
        return parse_orchestrator_with_rules(text)
