"""Shared real-time event hub for UI WebSockets and active Gemini Live sessions."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)

VoiceAnnouncer = Callable[[str], Awaitable[None]]


class RealtimeHub:
    """Broadcasts charge updates to connected UI clients and active voice sessions."""

    def __init__(self) -> None:
        self._ui_clients: set[WebSocket] = set()
        self._voice_announcers: dict[str, VoiceAnnouncer] = {}
        self._lock = asyncio.Lock()

    async def connect_ui(self, websocket: WebSocket) -> None:
        """Accept and register a UI WebSocket connection."""
        await websocket.accept()
        async with self._lock:
            self._ui_clients.add(websocket)

    async def disconnect_ui(self, websocket: WebSocket) -> None:
        """Unregister a UI WebSocket connection."""
        async with self._lock:
            self._ui_clients.discard(websocket)

    async def broadcast_ui(self, event_type: str, payload: dict[str, Any]) -> None:
        """Send a JSON event to all connected UI WebSocket clients."""
        message = {"type": event_type, "payload": payload}
        async with self._lock:
            clients = list(self._ui_clients)

        stale: list[WebSocket] = []
        for client in clients:
            try:
                await client.send_json(message)
            except Exception:
                stale.append(client)

        if stale:
            async with self._lock:
                for client in stale:
                    self._ui_clients.discard(client)

    async def register_voice(self, session_id: str, announcer: VoiceAnnouncer) -> None:
        """Register an active Gemini Live session announcer callback."""
        async with self._lock:
            self._voice_announcers[session_id] = announcer

    async def unregister_voice(self, session_id: str) -> None:
        """Unregister a Gemini Live session announcer."""
        async with self._lock:
            self._voice_announcers.pop(session_id, None)

    async def announce_to_voice(self, text: str) -> None:
        """Push a spoken announcement request into all active Gemini Live sessions."""
        async with self._lock:
            announcers = list(self._voice_announcers.values())

        for announcer in announcers:
            try:
                await announcer(text)
            except Exception as exc:
                logger.warning("Failed to announce to voice session: %s", exc)
