import logging
from typing import Any

from reachy_mini_conversation_app.sensei import tutor
from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class TutorStartSession(Tool):
    """Start an oral revision session on a lesson."""

    name = "tutor_start_session"
    description = (
        "Start revising a lesson with the current child, once they agreed. "
        "The server chooses the questions (not yet asked or failed last time first)."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "lesson_id": {
                "type": "integer",
                "description": "The lesson_id from the instructions or tutor_list_lessons.",
            },
            "max_questions": {
                "type": "integer",
                "description": "How many questions at most (default 10; 8 for a younger child).",
            },
        },
        "required": ["lesson_id"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Start the session on the server."""
        lesson_id = kwargs.get("lesson_id")
        max_questions = kwargs.get("max_questions")
        logger.info("Tool call: tutor_start_session lesson_id=%s max_questions=%s", lesson_id, max_questions)
        if not isinstance(lesson_id, int):
            return {"error": "lesson_id must be an integer"}
        return await tutor.start_session(lesson_id, max_questions if isinstance(max_questions, int) else None)
