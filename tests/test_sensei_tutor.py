"""Tests for the tutor mode calls (``sensei/tutor.py``): the points computed by sensei-dojo reach the model."""

from typing import Any

import pytest

from reachy_mini_conversation_app.sensei import tutor, client, context


class FakeServer:
    """Stand-in for ``client.request``: returns a canned answer per (method, path) and records the calls."""

    def __init__(self, answers: dict[tuple[str, str], Any]) -> None:
        """Keep the canned answers."""
        self.answers = answers
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []

    async def request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        """Answer like sensei-dojo would."""
        self.calls.append((method, path, json))
        return self.answers[(method, path)]


SUMMARY = {
    "session_id": 7,
    "asked": 6,
    "total": 6,
    "right": 4,
    "partial": 1,
    "wrong": 1,
    "skipped": 0,
    "to_review": [{"question": "Q1 ?", "expected_answer": "A1", "result": "wrong"}],
}

POINTS = {
    "earned_this_session": 34,
    "answer_points": 14,
    "session_bonus": 10,
    "lesson_bonus": 0,
    "streak_bonus": 10,
    "streak_days": 3,
    "full_session": True,
    "decay_level": 0,
    "capped": False,
    "balance": 210,
}


@pytest.fixture(autouse=True)
def _session(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test with tutor session 7 in progress (and leave the global context clean afterwards)."""
    monkeypatch.setattr(context, "current", context.SenseiContext(session_id=7))


@pytest.mark.asyncio
async def test_record_result_passes_points_earned(monkeypatch: pytest.MonkeyPatch) -> None:
    """The points of an answer are passed to the model as the server computed them."""
    server = FakeServer(
        {("POST", "/api/sessions/7/results"): {"recorded": True, "done": False, "remaining": 3, "points_earned": 3}}
    )
    monkeypatch.setattr(client, "request", server.request)

    result = await tutor.record_result("right", "photosynthèse")

    assert result == {"recorded": True, "remaining": 3, "points_earned": 3, "next_step": "Call tutor_next_question."}
    assert server.calls == [("POST", "/api/sessions/7/results", {"result": "right", "child_answer": "photosynthèse"})]


@pytest.mark.asyncio
async def test_record_result_without_points_from_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """An older server without points gives 0, not an error."""
    server = FakeServer({("POST", "/api/sessions/7/results"): {"recorded": True, "done": True, "remaining": 0}})
    monkeypatch.setattr(client, "request", server.request)

    result = await tutor.record_result("wrong", "")

    assert result["points_earned"] == 0
    assert result["next_step"] == "Call tutor_end_session."


@pytest.mark.asyncio
async def test_end_session_passes_points_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """The summary's points block reaches the model unchanged, with a note for the streak bonus."""
    server = FakeServer({("POST", "/api/sessions/7/end"): {**SUMMARY, "points": POINTS}})
    monkeypatch.setattr(client, "request", server.request)

    result = await tutor.end_session()

    points = result["points"]
    assert {key: value for key, value in points.items() if key != "notes"} == POINTS
    assert points["notes"] == ["Streak bonus: 3 days in a row with a real session."]
    assert "announce the points" in result["next_step"]
    assert result["to_review"] == ["Q1 ?"]
    assert context.current.session_id is None


@pytest.mark.asyncio
async def test_end_session_notes_explain_low_points(monkeypatch: pytest.MonkeyPatch) -> None:
    """Short session, mastered lesson and daily cap are explained in words, so the model invents no reason."""
    low = {
        **POINTS,
        "earned_this_session": 0,
        "answer_points": 0,
        "session_bonus": 0,
        "streak_bonus": 0,
        "full_session": False,
        "decay_level": 1,
        "capped": True,
    }
    server = FakeServer({("POST", "/api/sessions/7/end"): {**SUMMARY, "points": low}})
    monkeypatch.setattr(client, "request", server.request)

    notes = (await tutor.end_session())["points"]["notes"]

    assert len(notes) == 3
    assert notes[0].startswith("Too short to count as a real session")
    assert notes[1].startswith("Lesson already mastered")
    assert notes[2].startswith("Daily points limit reached")


@pytest.mark.asyncio
async def test_end_session_lesson_bonus_note(monkeypatch: pytest.MonkeyPatch) -> None:
    """The bonus for a lesson the child created is explained."""
    server = FakeServer({("POST", "/api/sessions/7/end"): {**SUMMARY, "points": {**POINTS, "lesson_bonus": 20}}})
    monkeypatch.setattr(client, "request", server.request)

    notes = (await tutor.end_session())["points"]["notes"]

    assert notes[0].startswith("Bonus because the child created this lesson")


@pytest.mark.asyncio
async def test_end_session_without_points_from_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """An older server without points: no points key and no announcement asked."""
    server = FakeServer({("POST", "/api/sessions/7/end"): SUMMARY})
    monkeypatch.setattr(client, "request", server.request)

    result = await tutor.end_session()

    assert "points" not in result
    assert "points" not in result["next_step"]


@pytest.mark.asyncio
async def test_calls_without_session() -> None:
    """Without a session in progress, nothing is sent to the server."""
    context.current.session_id = None

    assert "error" in await tutor.record_result("right", "")
    assert "error" in await tutor.end_session()
