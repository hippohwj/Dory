"""A scripted model that plays τ²'s airline tasks right, served by
dory.FakeLLMServer: it checks the whole Dory path (workflows, tool calls on
SQL tables, τ²'s evaluation) without a real model.

    as the user ("…oracle-user")   asks for the task, then ends the call
    as the agent ("…oracle-agent")  makes the task's gold tool calls in order,
                                    then tells the user the task's
                                    communicate_info

The user's first message names the task, so the agent knows which one it
plays. With it every task should get reward 1.0, on Dory as without it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Optional, Union

from dory import ChatReply, ChatRequest, ToolCallReply
from tau2.data_model.tasks import Task

STOP = "###STOP###"
_MARKER = re.compile(r"\[oracle task (\S+)\]")


class Oracle:
    """respond() for a FakeLLMServer. on_request, if given, sees every
    request first (a test can change the database there)."""

    def __init__(
        self,
        tasks: Iterable[Task],
        on_request: Optional[Callable[[ChatRequest], None]] = None,
    ) -> None:
        self.tasks = {task.id: task for task in tasks}
        self.on_request = on_request

    def __call__(self, request: ChatRequest) -> Union[str, ChatReply]:
        if self.on_request is not None:
            self.on_request(request)
        if request.model.endswith("user"):
            return self._user(request)
        return self._agent(request)

    def task_of(self, system_prompt: str) -> Task:
        """The task whose user instructions are in the user simulator's prompt."""
        prompt = _words(system_prompt)  # τ² indents the instructions in the prompt
        found = [t for t in self.tasks.values() if _words(str(t.user_scenario.instructions)) in prompt]
        if len(found) != 1:
            raise LookupError(f"{len(found)} tasks match the user simulator's prompt")
        return found[0]

    def _user(self, request: ChatRequest) -> str:
        if any(m.get("role") == "assistant" for m in request.messages):
            return STOP  # the user simulator's own earlier turns come as "assistant"
        task = self.task_of(request.last("system"))
        instructions = task.user_scenario.instructions
        reason = getattr(instructions, "reason_for_call", "")
        known = getattr(instructions, "known_info", None) or ""
        return f"[oracle task {task.id}] {reason} {known}".strip()

    def _agent(self, request: ChatRequest) -> Union[str, ChatReply]:
        first = next(m for m in request.messages if m.get("role") == "user")
        match = _MARKER.search(str(first.get("content")))
        if match is None:
            raise LookupError("the user did not name an oracle task")
        criteria = self.tasks[match.group(1)].evaluation_criteria
        actions = (criteria.actions if criteria else None) or []
        done = sum(1 for m in request.messages if m.get("role") == "tool")
        if done < len(actions):
            action = actions[done]
            return ChatReply(tool_calls=(ToolCallReply(action.name, action.arguments),))
        told = (criteria.communicate_info if criteria else None) or []
        return " ".join(["All done."] + list(told))


def _words(text: str) -> str:
    return " ".join(text.split())
