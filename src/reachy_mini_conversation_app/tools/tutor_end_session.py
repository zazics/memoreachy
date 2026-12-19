import logging
from typing import Any

from reachy_mini_conversation_app.sensei import tutor
from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class TutorEndSession(Tool):
    """End the tutor session and get its summary."""

    name = "tutor_end_session"
    description = (
        "End the revision session (all questions asked, or the child wants to stop) "
        "and get the summary: right, partial, wrong answers, the questions to review and the points earned."
    )
    parameters_schema: dict[str, Any] = {"type": "object", "properties": {}, "required": []}

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Close the session on the server and return the summary."""
        logger.info("Tool call: tutor_end_session")
        return await tutor.end_session()
