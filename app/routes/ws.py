"""WebSocket endpoints for live UI updates and Gemini Live voice streaming."""

from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.gemini_live import run_gemini_live_bridge

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/events")
async def ui_events_ws(websocket: WebSocket) -> None:
    """Keep a live WebSocket channel for real-time dock and harness updates."""
    hub = websocket.app.state.hub
    repo = websocket.app.state.repo
    await hub.connect_ui(websocket)
    try:
        await websocket.send_json(
            {"type": "resumen_updated", "payload": repo.get_resumen_dia().model_dump()}
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect_ui(websocket)


@router.websocket("/ws/voice")
async def gemini_live_ws(websocket: WebSocket) -> None:
    """Bridge browser audio/text to Gemini Live API."""
    await run_gemini_live_bridge(
        websocket=websocket,
        settings=websocket.app.state.settings,
        pey_client=websocket.app.state.pey_client,
        repo=websocket.app.state.repo,
        hub=websocket.app.state.hub,
    )
