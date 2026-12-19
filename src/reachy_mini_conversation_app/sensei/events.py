"""Background task listening to the ``sensei-dojo`` event stream (Server-Sent Events).

The phone never talks to the robot directly: it posts a request to the server, which pushes it on
``GET /api/reachy/events`` (decision of 2026-12-12). SSE was chosen over a WebSocket because the flow only goes
server -> robot and ``httpx`` (already a dependency) can read it. The task reconnects forever with a growing delay,
so the robot comes back online on its own after a PC or Wi-Fi restart, looking for the server again on the network
when it was found there (its address may have changed). While the stream is open the server shows
Reachy as online on the phone.
"""

import json
import asyncio
import logging
from typing import Any
from collections.abc import AsyncIterator

import httpx

from reachy_mini_conversation_app.sensei import modes, client
from reachy_mini_conversation_app.sensei.context import ChildInfo, LessonInfo
from reachy_mini_conversation_app.sensei.settings import (
    REQUEST_TIMEOUT_S,
    SENSEI_DOJO_URL_ENV,
    sensei_dojo_url,
    forget_discovered_url,
)


logger = logging.getLogger(__name__)

# The server sends a heartbeat every 15 s: no byte for 45 s means the connection is dead.
_READ_TIMEOUT_S = 45.0
_RETRY_MIN_S = 1.0
_RETRY_MAX_S = 30.0


async def _parse_sse(lines: AsyncIterator[str]) -> AsyncIterator[tuple[str, str]]:
    """Yield ``(event, data)`` pairs from the lines of an SSE stream; comments (heartbeats) are skipped."""
    event = "message"
    data_lines: list[str] = []
    async for line in lines:
        if not line:
            if data_lines:
                yield event, "\n".join(data_lines)
            event, data_lines = "message", []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data_lines.append(line[len("data:") :].strip())


async def _handle_request(payload: dict[str, Any]) -> None:
    """Start the mode asked on the phone for a child (and a lesson, for the tutor mode)."""
    request_id = payload.get("request_id")
    child_data = payload.get("child")
    if not isinstance(child_data, dict):
        logger.warning("Ignoring request %s without a child", request_id)
        return
    child = ChildInfo(
        id=int(child_data["id"]),
        first_name=str(child_data.get("first_name", "")),
        grade=str(child_data.get("grade") or ""),
        reachy_tone=str(child_data.get("reachy_tone") or ""),
    )
    lesson_data = payload.get("lesson")
    lesson = (
        LessonInfo(
            id=int(lesson_data["id"]),
            title=str(lesson_data.get("title", "")),
            subject=str(lesson_data.get("subject") or ""),
        )
        if isinstance(lesson_data, dict)
        else None
    )
    mode_name = str(payload.get("mode", ""))
    logger.info("Request %s from the phone: mode %s for %s", request_id, mode_name, child.first_name)
    error = modes.switch_mode(mode_name, child, lesson, wait_for_speech=False, request_id=request_id)
    if error is not None:
        logger.warning("Request %s refused: %s", request_id, error)
        try:
            await client.request("POST", f"/api/reachy/requests/{request_id}/ack", {"status": "cancelled"})
        except client.SenseiServerError as exc:
            logger.warning("Could not cancel request %s: %s", request_id, exc)


async def _listen_once(base_url: str) -> None:
    """Open the stream, publish the status, then handle events until the connection drops."""
    timeout = httpx.Timeout(REQUEST_TIMEOUT_S, read=_READ_TIMEOUT_S)
    async with httpx.AsyncClient(base_url=base_url, timeout=timeout) as http:
        async with http.stream("GET", "/api/reachy/events") as response:
            response.raise_for_status()
            logger.info("Connected to the sensei-dojo event stream at %s", base_url)
            await modes.publish_status()
            async for event, data in _parse_sse(response.aiter_lines()):
                if event != "reachy_request":
                    continue
                try:
                    payload = json.loads(data)
                except json.JSONDecodeError:
                    logger.warning("Ignoring a malformed event: %r", data[:200])
                    continue
                await _handle_request(payload)


async def run_forever() -> None:
    """Listen to the event stream for the whole life of the app, reconnecting after each failure."""
    delay = _RETRY_MIN_S
    warned_not_found = False
    while True:
        base_url = await sensei_dojo_url()
        if base_url is None:
            if not warned_not_found:
                logger.warning(
                    "sensei-dojo not found on the network and %s is not set: Reachy cannot receive requests "
                    "from the phone until the server is on",
                    SENSEI_DOJO_URL_ENV,
                )
                warned_not_found = True
        else:
            warned_not_found = False
            try:
                await _listen_once(base_url)
                delay = _RETRY_MIN_S  # the stream was up: the next drop starts again with a short delay
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                logger.warning("sensei-dojo event stream lost (%s); retrying in %.0f s", exc, delay)
                if isinstance(exc, httpx.TransportError):
                    forget_discovered_url()
        await asyncio.sleep(delay)
        delay = min(delay * 2, _RETRY_MAX_S)
