"""Who Reachy is talking to, in which mode, and the prompt parts derived from it.

This is only a cache on the robot: the truth (children, lessons, tutor session state) lives on ``sensei-dojo``.
It is set by a request made on the phone (``events``) or by a voice mode switch (``switch_mode`` tool), and read when
a realtime session starts: ``mode_prompt()`` is appended to the profile instructions and ``take_greeting_prompt()``
replaces the profile greeting once, so Reachy opens with the confirmation ("Ah ! Joséphine, tu veux commencer... ?").
"""

import logging
from dataclasses import dataclass


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChildInfo:
    """The child Reachy is talking to, as sent by ``sensei-dojo``."""

    id: int
    first_name: str
    grade: str = ""
    reachy_tone: str = ""


@dataclass(frozen=True)
class LessonInfo:
    """A lesson chosen for the tutor mode."""

    id: int
    title: str
    subject: str = ""


@dataclass
class SenseiContext:
    """Current mode and child; the tutor session id once a session is started."""

    mode: str = "normal"
    child: ChildInfo | None = None
    lesson: LessonInfo | None = None
    session_id: int | None = None
    request_id: int | None = None
    # Greeting to use once, for the session that opens right after a mode switch; None = the profile's own greeting.
    pending_greeting: str | None = None


current = SenseiContext()


def set_mode(
    mode: str,
    child: ChildInfo | None,
    lesson: LessonInfo | None,
    greeting: str | None,
    request_id: int | None = None,
) -> None:
    """Record a mode switch. A new mode always starts without a tutor session (the old one is left on the server)."""
    current.mode = mode
    current.child = child
    current.lesson = lesson
    current.session_id = None
    current.request_id = request_id
    current.pending_greeting = greeting
    logger.info(
        "Sensei context: mode=%s child=%s lesson=%s",
        mode,
        child.first_name if child else None,
        lesson.title if lesson else None,
    )


def mode_prompt() -> str:
    """Return the part of the session instructions that depends on the child and the lesson ('' if nobody is known).

    Injected at the end of the profile instructions because the profile files are static, while the child (name,
    age, tone chosen by the parent) and the lesson change at each request.
    """
    child = current.child
    if child is None:
        return ""
    lines = [
        "## WHO YOU ARE TALKING TO",
        f"You are talking with {child.first_name}" + (f" (school year: {child.grade})." if child.grade else "."),
    ]
    if child.reachy_tone:
        lines.append(f"How to talk to {child.first_name}, as asked by the parents: {child.reachy_tone}")
    lines.append(f"Always speak French with {child.first_name}, even though these instructions are in English.")
    if current.mode == "tutor":
        lines.append("")
        lines.append("## LESSON")
        if current.lesson is not None:
            subject = f" ({current.lesson.subject})" if current.lesson.subject else ""
            lines.append(
                f'Lesson chosen on the phone: "{current.lesson.title}"{subject}, lesson_id={current.lesson.id}.'
            )
        else:
            lines.append("No lesson was chosen on the phone: call tutor_list_lessons and offer two or three lessons.")
    return "\n".join(lines)


def take_greeting_prompt() -> str | None:
    """Return the one-shot greeting set by the last mode switch, then forget it.

    One-shot so that a later backend restart (network glitch, settings change) does not greet the child again.
    """
    greeting = current.pending_greeting
    current.pending_greeting = None
    return greeting
