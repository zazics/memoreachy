import logging
from typing import Any

from reachy_mini_conversation_app.sensei import tutor
from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class TutorNextQuestion(Tool):
    """Get the question to ask now in the tutor session."""

    name = "tutor_next_question"
    description = (
        "Get the question to ask now, with the expected answer (to judge the child's answer, never to read out) "
        "and the number of hints available. Calling it again before tutor_record_result returns the same question."
    )
    parameters_schema: dict[str, Any] = {"type": "object", "properties": {}, "required": []}

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Return the current question, or done when all were asked."""
        logger.info("Tool call: tutor_next_question")
        return await tutor.next_question()
