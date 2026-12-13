import logging
from typing import Any

from reachy_mini_conversation_app.sensei import tutor
from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class TutorRecordResult(Tool):
    """Record the result of the current question."""

    name = "tutor_record_result"
    description = (
        "Record how the child answered the current question, then move to the next one. "
        "Always call it before tutor_next_question."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "result": {
                "type": "string",
                "enum": list(tutor.RESULTS),
                "description": (
                    "right, partial (incomplete answer), wrong (wrong even after the hints) "
                    "or skipped (the child gave up without trying)."
                ),
            },
            "child_answer": {"type": "string", "description": "What the child said, briefly."},
        },
        "required": ["result"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Send the result to the server."""
        result = str(kwargs.get("result", ""))
        logger.info("Tool call: tutor_record_result result=%s", result)
        return await tutor.record_result(result, str(kwargs.get("child_answer") or ""))
