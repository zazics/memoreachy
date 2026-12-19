"""Thin async HTTP client to the ``sensei-dojo`` server (lessons, children, tutor sessions, Reachy status)."""

import logging
from typing import Any

import httpx

from reachy_mini_conversation_app.sensei.settings import (
    REQUEST_TIMEOUT_S,
    SENSEI_DOJO_URL_ENV,
    sensei_dojo_url,
    forget_discovered_url,
)


logger = logging.getLogger(__name__)

# Spoken by Reachy when the server cannot be reached: tool results the model reads aloud stay in French.
SERVER_DOWN_MESSAGE_FR = "Je n'arrive pas à joindre le serveur des leçons. Vérifie que l'ordinateur est allumé."


class SenseiServerError(Exception):
    """The ``sensei-dojo`` server is unreachable, not configured, or refused the request."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        """Keep the HTTP status (None when the server could not be reached at all)."""
        super().__init__(message)
        self.status_code = status_code


async def request(method: str, path: str, json: dict[str, Any] | None = None) -> Any:
    """Send one JSON request to ``sensei-dojo`` and return the decoded JSON answer.

    Raises:
        SenseiServerError: on a server not found, a network failure or an HTTP error (the server's ``detail`` is kept).

    """
    base_url = await sensei_dojo_url()
    if base_url is None:
        raise SenseiServerError(f"sensei-dojo not found on the network and {SENSEI_DOJO_URL_ENV} is not set")
    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=REQUEST_TIMEOUT_S) as client:
            response = await client.request(method, path, json=json)
    except httpx.HTTPError as exc:
        logger.warning("sensei-dojo %s %s failed: %s", method, path, exc)
        if isinstance(exc, httpx.TransportError):
            forget_discovered_url()  # the PC may have a new address
        raise SenseiServerError(f"sensei-dojo unreachable: {exc}") from exc
    if response.is_error:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        logger.warning("sensei-dojo %s %s answered %s: %s", method, path, response.status_code, detail)
        raise SenseiServerError(str(detail), response.status_code)
    return response.json()


def error_result(exc: SenseiServerError) -> dict[str, Any]:
    """Turn a server error into a tool result: what went wrong, and what Reachy can say to the child."""
    if exc.status_code is None:
        return {"error": str(exc), "say_to_child": SERVER_DOWN_MESSAGE_FR}
    return {"error": str(exc)}
