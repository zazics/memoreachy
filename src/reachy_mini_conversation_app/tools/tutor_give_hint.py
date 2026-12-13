import logging
from typing import Any

from reachy_mini_conversation_app.sensei import tutor
from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class TutorGiveHint(Tool):
    """Get the next hint of the current question."""

    name = "tutor_give_hint"
    description = (
        "Get the next hint of the current question, when the child does not know or answered wrong. "
        "Hints go from the vaguest to the most precise and never contain the answer."
    )
    parameters_schema: dict[str, Any] = {"type": "object", "properties": {}, "required": []}

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Return the next hint, or no_more_hints."""
        logger.info("Tool call: tutor_give_hint")
        return await tutor.give_hint()
