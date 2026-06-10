from typing import Sequence

from assistant_orchestrator.models import ToolSchema


TOOLS: tuple[ToolSchema, ...] = (
    ToolSchema(
        name="memory.write_fact",
        description="Store a concise durable fact as a proposed memory entry.",
        dangerous=False,
    ),
    ToolSchema(
        name="task.create_followup",
        description="Create a follow-up task with a compact summary and optional plan.",
        dangerous=False,
    ),
    ToolSchema(
        name="approval.request",
        description="Create an approval record and send a user confirmation before dangerous actions.",
        dangerous=True,
    ),
)


def select_tools(message: str, classification: str) -> Sequence[ToolSchema]:
    text = message.lower()
    if classification == "needs_confirmation":
        return [tool_by_name("approval.request")]
    if classification == "long_running_task":
        return [tool_by_name("task.create_followup")]
    if classification == "needs_tool":
        if any(word in text for word in ("remember", "save", "store", "note")):
            return [tool_by_name("memory.write_fact")]
        return [tool_by_name("task.create_followup"), tool_by_name("memory.write_fact")]
    return []


def tool_by_name(name: str) -> ToolSchema:
    for tool in TOOLS:
        if tool.name == name:
            return tool
    raise KeyError(name)

