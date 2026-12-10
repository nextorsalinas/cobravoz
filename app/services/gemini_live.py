"""Bidirectional Gemini Live WebSocket bridge for CobraVoz counter voice control."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from app.config import CATEGORIES, Settings, build_genai_client
from app.models import CobroCreate
from app.services.cobro_ops import execute_create_cobro
from app.services.db import CobroRepository
from app.services.parser import classify_category
from app.services.pey import PeyAPIError, PeyClient
from app.services.realtime import RealtimeHub

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "Eres CobraVoz, el asistente de cobro presencial por voz de una estética mexicana.\n"
    "Habla en español mexicano natural, cálido y breve (máximo 1-2 oraciones).\n"
    "Cuando te pidan cobrar o apartar un servicio:\n"
    "1) Llama de inmediato a la herramienta crear_cobro.\n"
    f"2) Clasifica siempre en una de estas categorías exactas: {', '.join(CATEGORIES)}.\n"
    "3) Si dicen 'apartado' o 'anticipo', usa tipo='apartado' y captura cita_fecha si la mencionan.\n"
    "4) Una vez creado el QR, indica brevemente que el QR CoDi ya está en pantalla para que la clienta lo escanee.\n"
    "Cuando pregunten cuánto llevan vendido, pendiente o por categoría, llama a consultar_resumen.\n"
    "Cuando recibas una notificación del sistema de pago recibido, anúncialo con entusiasmo y claridad."
)


def _build_live_tools() -> list[dict[str, Any]]:
    return [
        {
            "function_declarations": [
                {
                    "name": "crear_cobro",
                    "description": (
                        "Genera un QR de cobro CoDi real con Pey y lo muestra en la pantalla del mostrador."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "amount": {
                                "type": "number",
                                "description": "Monto a cobrar en pesos mexicanos (MXN), mayor a 0.",
                            },
                            "concept": {
                                "type": "string",
                                "description": "Concepto corto del servicio o apartado.",
                            },
                            "cliente": {
                                "type": "string",
                                "description": "Nombre de la clienta. Usa 'Clienta' si no se menciona.",
                            },
                            "categoria": {
                                "type": "string",
                                "enum": list(CATEGORIES),
                                "description": "Categoría exacta del servicio de estética.",
                            },
                            "tipo": {
                                "type": "string",
                                "enum": ["servicio", "apartado"],
                                "description": "Usa 'apartado' si es anticipo/apartado de cita.",
                            },
                            "cita_fecha": {
                                "type": "string",
                                "description": "Día o fecha de la cita si es apartado (opcional).",
                            },
                        },
                        "required": ["amount", "concept", "categoria"],
                    },
                },
                {
                    "name": "consultar_resumen",
                    "description": (
                        "Consulta el total cobrado hoy, pagos pendientes, apartados y desglose por categoría."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {},
                    },
                },
            ]
        }
    ]


async def run_gemini_live_bridge(
    websocket: WebSocket,
    settings: Settings,
    pey_client: PeyClient,
    repo: CobroRepository,
    hub: RealtimeHub,
) -> None:
    """Handle a browser WebSocket connected for Gemini Live voice interaction."""
    await websocket.accept()
    if not settings.gemini_configured:
        await websocket.send_json(
            {
                "type": "voice_unavailable",
                "message": "Falta GEMINI_API_KEY o configuración de Vertex AI para activar la voz de CobraVoz. Puedes usar la barra de texto.",
            }
        )
        await websocket.close(code=1000)
        return

    from google.genai import types

    session_id = str(uuid.uuid4())
    client = build_genai_client(settings)
    live_config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=SYSTEM_INSTRUCTION,
        tools=_build_live_tools(),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )

    try:
        async with client.aio.live.connect(
            model=settings.gemini_live_model,
            config=live_config,
        ) as session:
            async def _announce(message_text: str) -> None:
                await session.send_client_content(
                    turns=types.Content(
                        role="user",
                        parts=[types.Part(text=f"[NOTIFICACION DEL SISTEMA]: {message_text}")],
                    ),
                    turn_complete=True,
                )

            await hub.register_voice(session_id, _announce)
            await websocket.send_json({"type": "voice_ready", "model": settings.gemini_live_model})

            async def _browser_to_gemini() -> None:
                while True:
                    packet = await websocket.receive()
                    if packet.get("type") == "websocket.disconnect":
                        break
                    audio_bytes = packet.get("bytes")
                    if audio_bytes:
                        await session.send_realtime_input(
                            audio=types.Blob(data=audio_bytes, mime_type="audio/pcm;rate=16000")
                        )
                        continue
                    text_msg = packet.get("text")
                    if text_msg:
                        try:
                            data = json.loads(text_msg)
                        except json.JSONDecodeError:
                            data = {"type": "text", "text": text_msg}
                        if data.get("type") == "text" and data.get("text"):
                            await session.send_client_content(
                                turns=types.Content(
                                    role="user",
                                    parts=[types.Part(text=str(data["text"]))],
                                ),
                                turn_complete=True,
                            )

            async def _gemini_to_browser() -> None:
                while True:
                    async for server_msg in session.receive():
                        content = getattr(server_msg, "server_content", None)
                        if content is not None:
                            in_tx = getattr(content, "input_transcription", None)
                            if in_tx and getattr(in_tx, "text", None):
                                await websocket.send_json(
                                    {"type": "transcript_user", "text": in_tx.text}
                                )
                            out_tx = getattr(content, "output_transcription", None)
                            if out_tx and getattr(out_tx, "text", None):
                                await websocket.send_json(
                                    {"type": "transcript_ai", "text": out_tx.text}
                                )
                            model_turn = getattr(content, "model_turn", None)
                            if model_turn and getattr(model_turn, "parts", None):
                                for part in model_turn.parts:
                                    inline = getattr(part, "inline_data", None)
                                    if inline and getattr(inline, "data", None):
                                        await websocket.send_bytes(inline.data)
                            if getattr(content, "turn_complete", False):
                                await websocket.send_json({"type": "turn_complete"})

                        tool_call = getattr(server_msg, "tool_call", None)
                        if tool_call and getattr(tool_call, "function_calls", None):
                            responses: list[types.FunctionResponse] = []
                            for fn_call in tool_call.function_calls:
                                fn_name = fn_call.name
                                args = dict(fn_call.args or {})
                                result = await _execute_live_tool(
                                    fn_name, args, pey_client, repo, hub, websocket
                                )
                                responses.append(
                                    types.FunctionResponse(
                                        id=fn_call.id,
                                        name=fn_name,
                                        response=result,
                                    )
                                )
                            await session.send_tool_response(function_responses=responses)

            recv_task = asyncio.create_task(_browser_to_gemini())
            send_task = asyncio.create_task(_gemini_to_browser())
            done, pending = await asyncio.wait(
                [recv_task, send_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
                    raise exc
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.exception("Gemini Live session error: %s", exc)
        try:
            await websocket.send_json({"type": "voice_error", "message": str(exc)})
        except Exception:
            pass
    finally:
        await hub.unregister_voice(session_id)


async def _execute_live_tool(
    fn_name: str,
    args: dict[str, Any],
    pey_client: PeyClient,
    repo: CobroRepository,
    hub: RealtimeHub,
    websocket: WebSocket,
) -> dict[str, Any]:
    if fn_name == "consultar_resumen":
        resumen = repo.get_resumen_dia()
        return resumen.model_dump()

    if fn_name == "crear_cobro":
        try:
            concept = str(args.get("concept") or "Servicio de estética")
            raw_cat = args.get("categoria")
            categoria = raw_cat if raw_cat in CATEGORIES else classify_category(concept)
            payload = CobroCreate(
                amount=float(args["amount"]),
                concept=concept,
                cliente=str(args.get("cliente") or "Clienta"),
                categoria=categoria,  # type: ignore[arg-type]
                tipo="apartado" if args.get("tipo") == "apartado" else "servicio",
                cita_fecha=args.get("cita_fecha"),
            )
            record = await execute_create_cobro(payload, pey_client, repo, hub)
            return {
                "ok": True,
                "codi_qr_id": record.codi_qr_id,
                "num_ref": record.num_ref,
                "amount": record.amount,
                "concept": record.concept,
                "categoria": record.categoria,
            }
        except PeyAPIError as exc:
            await hub.broadcast_ui(
                "pey_error",
                {"status_code": exc.status_code, "error_type": exc.error_type, "message": exc.message},
            )
            await websocket.send_json({"type": "voice_error", "message": exc.message})
            return {"ok": False, "error": exc.message, "error_type": exc.error_type}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return {"ok": False, "error": f"Herramienta desconocida: {fn_name}"}
