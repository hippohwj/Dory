"""A small dynamic tool-calling runner for Dory workflows.

It keeps the useful surface of ``dbos-openai-agents`` without depending on
its durable runner:

* every model turn is a Dory compute step;
* existing OpenAI Agents SDK ``@function_tool`` objects are reused;
* the model remains free to choose tools and construct the workflow;
* tool schemas are generated from ``FunctionTool`` automatically.

The database operation inside each function tool must still use a Dory
``@SQLAlchemyDatasource.transaction()`` function.  A normal ``@DBOS.step()``
or a separately committed connection is not part of Dory's transaction.
"""

from __future__ import annotations

import inspect
import json
from dataclasses import dataclass
from typing import Any

from agents import Agent, RunContextWrapper
from agents.tool import FunctionTool
from agents.tool_context import ToolContext
from dbos import DBOS
from openai import AsyncOpenAI
from dbos import dory


# The client is process configuration, not step input. MiniDoryRunner.run()
# obtains it from the agent's OpenAIChatCompletionsModel before the first turn.
_client: AsyncOpenAI | None = None


@dataclass
class MiniDoryRunResult:
    """The small part of RunResult used by dbos_agent.py."""

    final_output: str
    turns: int


def _tool_schema(tool: FunctionTool) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.params_json_schema,
            "strict": tool.strict_json_schema,
        },
    }


@DBOS.step(dory={"version": "mini-dory-chat-completions-v1"})
async def _model_turn(
    model: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]],
) -> dict[str, Any]:
    """Make exactly one model call and return only canonical data."""

    if _client is None:
        raise RuntimeError("MiniDoryRunner has no OpenAI client")

    response = await _client.chat.completions.create(
        model=model,
        messages=messages,
        tools=tools,
        tool_choice="auto",
    )
    message = response.choices[0].message

    return {
        "content": message.content or "",
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.function.name,
                    "arguments": call.function.arguments or "{}",
                },
            }
            for call in (message.tool_calls or [])
        ],
    }


@DBOS.step(dory={"version": "mini-dory-tool-message-v1"})
def _tool_message(call_id: str, result: Any) -> dict[str, Any]:
    """Serialize a tool result without losing its Dory step lineage."""

    return {
        "role": "tool",
        "tool_call_id": call_id,
        "content": json.dumps(result, sort_keys=True, default=str),
    }


async def _maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


class MiniDoryRunner:
    @classmethod
    async def run(
        cls,
        agent: Agent[Any],
        request: str,
        *,
        context: Any,
        hooks: Any | None = None,
        max_turns: int = 20,
    ) -> MiniDoryRunResult:
        """Run a dynamic function-calling loop inside a Dory workflow.

        This intentionally supports the subset used by the TPC-C example:
        static string instructions, ``OpenAIChatCompletionsModel``, and local
        ``FunctionTool`` tools. Handoffs, streaming, approvals, guardrails and
        hosted tools remain the responsibility of the full Agents SDK runner.
        """

        global _client

        if not isinstance(agent.instructions, str):
            raise TypeError("MiniDoryRunner requires string agent instructions")

        model = agent.model
        model_name = getattr(model, "model", None)
        client = getattr(model, "_client", None)
        if not isinstance(model_name, str) or not isinstance(client, AsyncOpenAI):
            raise TypeError(
                "MiniDoryRunner requires Agent(model=OpenAIChatCompletionsModel(...))"
            )
        _client = client

        if not all(isinstance(tool, FunctionTool) for tool in agent.tools):
            raise TypeError("MiniDoryRunner currently supports FunctionTool tools only")

        tools: list[FunctionTool] = list(agent.tools)  # type: ignore[list-item]
        tools_by_name = {tool.name: tool for tool in tools}
        if len(tools_by_name) != len(tools):
            raise ValueError("tool names must be unique")

        schemas = [_tool_schema(tool) for tool in tools]
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": agent.instructions},
            {"role": "user", "content": request},
        ]
        run_context = RunContextWrapper(context=context)

        for turn in range(1, max_turns + 1):
            reply = await _model_turn(model_name, messages, schemas)
            tool_calls = reply["tool_calls"]

            if not tool_calls:
                return MiniDoryRunResult(
                    final_output=str(reply["content"]),
                    turns=turn,
                )

            assistant_message: dict[str, Any] = {
                "role": "assistant",
                "content": reply["content"],
                "tool_calls": tool_calls,
            }
            messages.append(assistant_message)

            # Sequential execution gives Dory a deterministic database-step
            # order even when a model returns several tool calls in one turn.
            for call in tool_calls:
                function = call["function"]
                name = function["name"]
                arguments = function["arguments"]
                tool = tools_by_name.get(name)

                if tool is None:
                    result: Any = {"error": f"unknown tool: {name}"}
                else:
                    tool_context = ToolContext.from_agent_context(
                        run_context,
                        tool_call_id=call["id"],
                        tool_name=name,
                        tool_arguments=arguments,
                        agent=agent,
                    )
                    if hooks is not None:
                        await _maybe_await(hooks.on_tool_start(run_context, agent, tool))
                    result = await tool.on_invoke_tool(tool_context, arguments)
                    if hooks is not None:
                        await _maybe_await(
                            hooks.on_tool_end(run_context, agent, tool, result)
                        )

                messages.append(_tool_message(call["id"], result))

        raise RuntimeError(f"agent exceeded {max_turns} turns")


print("hello")

print("permission test")

print("hello from mini dory runner")

print("test")


