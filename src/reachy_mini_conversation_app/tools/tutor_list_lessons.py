import logging
from typing import Any

from reachy_mini_conversation_app.sensei import tutor
from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class TutorListLessons(Tool):
    """List the lessons the current child can revise."""

    name = "tutor_list_lessons"
    description = (
        "List the ready lessons of the child's classroom (most recent first), to offer two or three of them. "
        "Pass first_name when you do not know yet who you are talking to."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "first_name": {"type": "string", "description": "The child's first name, if not known yet."},
        },
        "required": [],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Return the lessons, identifying the child by first name if needed."""
        first_name = kwargs.get("first_name")
        logger.info("Tool call: tutor_list_lessons first_name=%s", first_name)
        return await tutor.list_lessons(str(first_name) if first_name else None)
