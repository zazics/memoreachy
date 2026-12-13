"""Registry of the Reachy modes and the mode switch.

A mode is a profile under ``profiles/`` (prompt, voice, tools) plus the way Reachy greets the child when it starts.
Adding a mode = adding a profile folder and an entry in ``MODES``. The modes are published to ``sensei-dojo`` so the
phone can offer them.

A switch goes through ``LocalStream.apply_personality``, which restarts the realtime backend with the new profile:
the new session then reads ``context.mode_prompt()`` and the one-shot greeting. When the switch is asked by the
model itself (``switch_mode`` tool), it must be deferred: restarting the backend from inside a tool call would cut
Reachy in the middle of its answer, so the switch waits until the answer has been spoken.
"""

import asyncio
import logging
from typing import Protocol
from dataclasses import dataclass

from reachy_mini_conversation_app.config import config
from reachy_mini_conversation_app.sensei import client, context
from reachy_mini_conversation_app.sensei.context import ChildInfo, LessonInfo


logger = logging.getLogger(__name__)

# Time for the answer that follows the tool call to start, before waiting for it to end.
_SPEECH_START_DELAY_S = 1.5
_SPEECH_END_TIMEOUT_S = 20.0


@dataclass(frozen=True)
class Mode:
    """One Reachy mode: the profile it uses and how Reachy greets the child when the mode starts.

    The greetings are instructions to the model (in English); ``{name}`` and ``{lesson}`` are filled in.
    """

    name: str
    profile: str
    label: str  # shown on the phone
    needs_lesson: bool
    greeting: str
    greeting_with_lesson: str = ""


MODES: dict[str, Mode] = {
    mode.name: mode
    for mode in (
        Mode(
            name="normal",
            profile="normal",
            label="Chat with Reachy",
            needs_lesson=False,
            greeting="Greet {name} by name, in French, in one short sentence, and ask what they would like to do.",
        ),
        Mode(
            name="tutor",
            profile="tutor",
            label="Review a lesson",
            needs_lesson=True,
            greeting=(
                "Greet {name} by name, in French, and ask whether they want to revise a lesson now "
                "(for example: « Ah ! {name}, on révise une leçon ? »). If they agree, call tutor_list_lessons."
            ),
            greeting_with_lesson=(
                'Greet {name} by name, in French, and ask whether they want to start the lesson "{lesson}" now '
                "(for example: « Ah ! {name}, tu veux commencer la leçon sur {lesson} ? »). "
                "Wait for their answer before calling tutor_start_session."
            ),
        ),
    )
}


class _Speaker(Protocol):
    async def finish_speaking(self, timeout: float = ...) -> None: ...


class ModeHost(Protocol):
    """What the mode switch needs from ``console.LocalStream`` (a Protocol avoids importing the console here)."""

    @property
    def handler(self) -> _Speaker:
        """Return the active conversation handler (replaced at each backend restart)."""
        ...

    async def apply_personality(self, profile: str | None) -> str:
        """Select a profile and restart the realtime backend with it."""
        ...


_host: ModeHost | None = None
# Keep a reference to the pending switch so the task is not garbage-collected before it runs.
_switch_task: "asyncio.Task[None] | None" = None


def attach_host(host: ModeHost) -> None:
    """Register the stream that owns the realtime backend (called once by ``LocalStream.launch``)."""
    global _host
    _host = host
    profile = config.REACHY_MINI_CUSTOM_PROFILE
    context.current.mode = next((m.name for m in MODES.values() if m.profile == profile), "normal")


def greeting_for(mode: Mode, child: ChildInfo | None, lesson: LessonInfo | None) -> str | None:
    """Return the one-shot greeting for a mode switch, or None to keep the profile's own greeting."""
    if child is None:
        return None
    if lesson is not None and mode.greeting_with_lesson:
        return mode.greeting_with_lesson.format(name=child.first_name, lesson=lesson.title)
    return mode.greeting.format(name=child.first_name, lesson="")


def switch_mode(
    mode_name: str,
    child: ChildInfo | None,
    lesson: LessonInfo | None,
    *,
    wait_for_speech: bool,
    request_id: int | None = None,
) -> str | None:
    """Record the new mode and schedule the profile change on the running loop.

    Args:
        mode_name: a key of ``MODES``.
        child: the child; None keeps the current one (voice switch).
        lesson: the lesson for the tutor mode, if one was chosen.
        wait_for_speech: True when called from a tool, so Reachy finishes its sentence before the restart.
        request_id: the phone request being served, acknowledged once the mode is applied.

    Returns:
        An error message, or None when the switch was scheduled.

    """
    global _switch_task
    mode = MODES.get(mode_name)
    if mode is None:
        return f"Unknown mode {mode_name!r}. Available modes: {', '.join(MODES)}."
    if _host is None:
        return "The conversation is not running."
    child = child or context.current.child
    context.set_mode(mode.name, child, lesson, greeting_for(mode, child, lesson), request_id)
    if _switch_task is not None and not _switch_task.done():
        _switch_task.cancel()  # a newer request wins
    _switch_task = asyncio.get_running_loop().create_task(
        _apply(_host, mode, wait_for_speech, request_id), name="sensei-switch-mode"
    )
    return None


async def _apply(host: ModeHost, mode: Mode, wait_for_speech: bool, request_id: int | None) -> None:
    """Apply the mode's profile (restarting the backend), then tell the server."""
    if wait_for_speech:
        await asyncio.sleep(_SPEECH_START_DELAY_S)
        await host.handler.finish_speaking(_SPEECH_END_TIMEOUT_S)
    try:
        await host.apply_personality(mode.profile)
    except Exception as exc:  # a bad profile must not kill the conversation: report it and stay in the old mode
        logger.error("Could not apply the profile of mode %s: %s", mode.name, exc)
        return
    logger.info("Mode %s applied", mode.name)
    if request_id is not None:
        try:
            await client.request("POST", f"/api/reachy/requests/{request_id}/ack", {"status": "taken"})
        except client.SenseiServerError as exc:
            logger.warning("Could not acknowledge request %s: %s", request_id, exc)
    await publish_status()


async def publish_status() -> None:
    """Publish the available modes and the current mode to ``sensei-dojo`` (read by the phone)."""
    payload = {
        "modes": [{"name": m.name, "label": m.label, "needs_lesson": m.needs_lesson} for m in MODES.values()],
        "current_mode": context.current.mode,
        "current_child_id": context.current.child.id if context.current.child else None,
    }
    try:
        await client.request("PUT", "/api/reachy/status", payload)
    except client.SenseiServerError as exc:
        logger.warning("Could not publish the Reachy status: %s", exc)
