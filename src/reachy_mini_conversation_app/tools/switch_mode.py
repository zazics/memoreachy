import logging
from typing import Any

from reachy_mini_conversation_app.sensei import modes
from reachy_mini_conversation_app.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class SwitchMode(Tool):
    """Switch Reachy to another mode (normal conversation, tutor...) by voice."""

    name = "switch_mode"
    description = (
        "Switch to another mode when the child asks for it: 'tutor' to revise a school lesson, 'normal' to just chat. "
        "Say one short sentence first; the switch happens once you have finished speaking."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "mode": {"type": "string", "enum": list(modes.MODES), "description": "The mode to switch to."},
        },
        "required": ["mode"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Schedule the switch; it waits for the end of Reachy's sentence because it restarts the session."""
        mode = str(kwargs.get("mode", ""))
        logger.info("Tool call: switch_mode mode=%s", mode)
        error = modes.switch_mode(mode, None, None, wait_for_speech=True)
        if error is not None:
            return {"error": error}
        return {"status": "switching", "mode": mode}
