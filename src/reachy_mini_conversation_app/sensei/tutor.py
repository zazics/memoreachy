"""Tutor mode (method 1, oral active recall): the calls behind the ``tutor_*`` tools.

"The server decides WHAT, the LLM decides HOW": ``sensei-dojo`` picks the questions, keeps the current one and the
hints already given, and stores the results. These functions only forward the model's calls and shape the answers
so the model knows what to say next. Each returns a tool result dict (``{"error": ...}`` on failure, never raises).
"""

import logging
from typing import Any

from reachy_mini_conversation_app.sensei import client, context
from reachy_mini_conversation_app.sensei.context import ChildInfo, LessonInfo


logger = logging.getLogger(__name__)

RESULTS = ("right", "partial", "wrong", "skipped")
_NO_SESSION = {"error": "No tutor session in progress: call tutor_start_session first."}


async def _find_child(first_name: str) -> ChildInfo | None:
    """Find a child of the family by first name (case and accents as typed by the parent; spoken names vary)."""
    children = await client.request("GET", "/api/children")
    wanted = first_name.strip().casefold()
    for child in children:
        if str(child.get("first_name", "")).casefold() == wanted:
            return ChildInfo(
                id=int(child["id"]),
                first_name=str(child["first_name"]),
                grade=str(child.get("grade") or ""),
                reachy_tone=str(child.get("reachy_tone") or ""),
            )
    return None


async def list_lessons(first_name: str | None) -> dict[str, Any]:
    """Ready lessons of the child's classroom; identifies the child by first name when nobody is known yet."""
    try:
        if context.current.child is None or (
            first_name and first_name.strip().casefold() != context.current.child.first_name.casefold()
        ):
            if not first_name:
                return {"error": "I do not know who I am talking to: ask the child's first name and call again."}
            child = await _find_child(first_name)
            if child is None:
                return {"error": f"No child named {first_name!r} in the family. Ask the child to repeat their name."}
            context.current.child = child
        child = context.current.child
        lessons = await client.request("GET", f"/api/lessons?child_id={child.id}")
    except client.SenseiServerError as exc:
        return client.error_result(exc)
    ready = [
        {"lesson_id": lesson["id"], "title": lesson["title"], "subject": lesson["subject"]}
        for lesson in lessons
        if lesson.get("status") == "ready" and lesson.get("question_count")
    ]
    if not ready:
        return {"child": child.first_name, "lessons": [], "note": "No lesson ready for this child's classroom."}
    return {"child": child.first_name, "lessons": ready[:8]}  # most recent first, as sent by the server


async def start_session(lesson_id: int, max_questions: int | None) -> dict[str, Any]:
    """Start a session on a lesson for the current child."""
    child = context.current.child
    if child is None:
        return {"error": "I do not know who I am talking to: call tutor_list_lessons with the child's first name."}
    payload: dict[str, Any] = {"child_id": child.id, "lesson_id": lesson_id}
    if max_questions:
        payload["max_questions"] = max_questions
    try:
        session = await client.request("POST", "/api/sessions", payload)
    except client.SenseiServerError as exc:
        return client.error_result(exc)
    context.current.session_id = int(session["id"])
    context.current.lesson = LessonInfo(id=lesson_id, title=session["lesson_title"], subject=session["lesson_subject"])
    return {
        "session_started": True,
        "lesson": session["lesson_title"],
        "questions": session["total"],
        "next_step": "Announce the number of questions in one sentence, then call tutor_next_question.",
    }


async def next_question() -> dict[str, Any]:
    """Return the question to ask now (the server only moves on once a result is recorded)."""
    session_id = context.current.session_id
    if session_id is None:
        return _NO_SESSION
    try:
        question = await client.request("GET", f"/api/sessions/{session_id}/next")
    except client.SenseiServerError as exc:
        return client.error_result(exc)
    if question["done"]:
        return {"done": True, "next_step": "All questions were asked: call tutor_end_session."}
    return {
        "done": False,
        "question": question["question"],
        "position": f"{question['index']}/{question['total']}",
        "kind": question["kind"],
        "difficulty": question["difficulty"],
        # Visible to the model only to judge the answer; the prompt forbids saying it before the hints are used.
        "expected_answer_do_not_say": question["expected_answer"],
        "hints_total": question["hints_total"],
    }


async def give_hint() -> dict[str, Any]:
    """Next graded hint of the current question."""
    session_id = context.current.session_id
    if session_id is None:
        return _NO_SESSION
    try:
        hint = await client.request("POST", f"/api/sessions/{session_id}/hint")
    except client.SenseiServerError as exc:
        return client.error_result(exc)
    if hint["no_more_hints"]:
        return {
            "no_more_hints": True,
            "next_step": (
                "Make up one careful hint yourself, without the answer."
                if hint["hints_total"] == 0
                else "All hints were given: explain the expected answer simply, then call tutor_record_result."
            ),
        }
    return {"hint": hint["hint"], "hint_number": f"{hint['hints_given']}/{hint['hints_total']}"}


async def record_result(result: str, child_answer: str) -> dict[str, Any]:
    """Record the result of the current question and move to the next one."""
    session_id = context.current.session_id
    if session_id is None:
        return _NO_SESSION
    if result not in RESULTS:
        return {"error": f"result must be one of {', '.join(RESULTS)}"}
    try:
        recorded = await client.request(
            "POST", f"/api/sessions/{session_id}/results", {"result": result, "child_answer": child_answer}
        )
    except client.SenseiServerError as exc:
        return client.error_result(exc)
    next_step = "Call tutor_end_session." if recorded["done"] else "Call tutor_next_question."
    return {
        "recorded": True,
        "remaining": recorded["remaining"],
        # Computed by the server (halving and daily cap included); the profile keeps it for the end of the session.
        "points_earned": int(recorded.get("points_earned", 0)),
        "next_step": next_step,
    }


_POINTS_FIELDS = (
    "earned_this_session",
    "answer_points",
    "session_bonus",
    "lesson_bonus",
    "streak_bonus",
    "streak_days",
    "full_session",
    "decay_level",
    "capped",
    "balance",
)


def _points_for_model(points: dict[str, Any]) -> dict[str, Any]:
    """Shape the summary's ``points`` block for the model: the server's numbers plus notes explaining them.

    The robot computes nothing: every number comes from ``sensei-dojo``. The notes only turn the flags into words, so
    the model can say why a session earned little without guessing (or inventing a number).
    """
    shaped: dict[str, Any] = {field: points[field] for field in _POINTS_FIELDS if field in points}
    notes: list[str] = []
    if not points.get("full_session", True):
        notes.append("Too short to count as a real session: no session bonus, and it does not count for the streak.")
    if points.get("lesson_bonus"):
        notes.append("Bonus because the child created this lesson themselves (photos taken with the phone).")
    if points.get("streak_bonus"):
        notes.append(f"Streak bonus: {points.get('streak_days')} days in a row with a real session.")
    if points.get("decay_level"):
        notes.append("Lesson already mastered: its points are halved, suggest another lesson next time.")
    if points.get("capped"):
        notes.append(
            "Daily points limit reached: more revision today still helps learning but earns few or no points."
        )
    if notes:
        shaped["notes"] = notes
    return shaped


async def end_session() -> dict[str, Any]:
    """Close the session and return the summary to comment on."""
    session_id = context.current.session_id
    if session_id is None:
        return _NO_SESSION
    try:
        summary = await client.request("POST", f"/api/sessions/{session_id}/end")
    except client.SenseiServerError as exc:
        return client.error_result(exc)
    context.current.session_id = None
    result: dict[str, Any] = {
        "asked": summary["asked"],
        "right": summary["right"],
        "partial": summary["partial"],
        "wrong": summary["wrong"],
        "skipped": summary["skipped"],
        "to_review": [item["question"] for item in summary["to_review"]][:3],
    }
    points = summary.get("points")
    if isinstance(points, dict):
        result["points"] = _points_for_model(points)
        result["next_step"] = (
            "Comment: what went well first, then one or two things to review. Then announce the points briefly and "
            "warmly, using only the numbers in points. Then ask what to do next."
        )
    else:  # older server without the points system: no announcement
        result["next_step"] = (
            "Comment: what went well first, then one or two things to review. Then ask what to do next."
        )
    return result
