from __future__ import annotations

import inspect
import json
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from agents import Agent, RunContextWrapper
from agents.tool import FunctionTool
from agents.tool_context import ToolContext
from dbos import DBOS
from openai import AsyncOpenAI



_current_client: ContextVar[AsyncOpenAI | None] = ContextVar(
    "mini_dory_client",
    default=None,
)


@dataclass
class MiniDoryRunResult:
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
    """Make one model call and return serializable data."""

    client = _current_client.get()

    if client is None:
        raise RuntimeError(
            "MiniDoryRunner has no client in this execution context"
        )

    response = await client.chat.completions.create(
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
                    "arguments": (
                        call.function.arguments or "{}"
                    ),
                },
            }
            for call in (message.tool_calls or [])
        ],
    }


@DBOS.step(dory={"version": "mini-dory-tool-message-v1"})
def _tool_message(
    call_id: str,
    result: Any,
) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": call_id,
        "content": json.dumps(
            result,
            sort_keys=True,
            default=str,
        ),
    }


async def _maybe_await(value: Any) -> Any:
    return (
        await value
        if inspect.isawaitable(value)
        else value
    )


class MiniDoryRunner:
    def __init__(self, client: AsyncOpenAI):
        self.client = client

    async def run(
        self,
        agent: Agent[Any],
        request: str,
        *,
        context: Any,
        hooks: Any | None = None,
        max_turns: int = 20,
    ) -> MiniDoryRunResult:
        if not isinstance(agent.instructions, str):
            raise TypeError(
                "MiniDoryRunner requires string agent instructions"
            )

        model_name = getattr(
            agent.model,
            "model",
            None,
        )

        if (
            not isinstance(model_name, str)
            or not isinstance(self.client, AsyncOpenAI)
        ):
            raise TypeError(
                "MiniDoryRunner requires "
                "OpenAIChatCompletionsModel and AsyncOpenAI"
            )

        if not all(
            isinstance(tool, FunctionTool)
            for tool in agent.tools
        ):
            raise TypeError(
                "MiniDoryRunner supports FunctionTool tools only"
            )

        tools: list[FunctionTool] = list(agent.tools)

        tools_by_name = {
            tool.name: tool
            for tool in tools
        }

        if len(tools_by_name) != len(tools):
            raise ValueError(
                "Tool names must be unique"
            )

        schemas = [
            _tool_schema(tool)
            for tool in tools
        ]

        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": agent.instructions,
            },
            {
                "role": "user",
                "content": request,
            },
        ]

        run_context = RunContextWrapper(
            context=context
        )


        token = _current_client.set(self.client)

        try:
            for turn in range(1, max_turns + 1):
                reply = await _model_turn(
                    model_name,
                    messages,
                    schemas,
                )

                tool_calls = reply["tool_calls"]

                if not tool_calls:
                    return MiniDoryRunResult(
                        final_output=str(
                            reply["content"]
                        ),
                        turns=turn,
                    )

                assistant_message: dict[str, Any] = {
                    "role": "assistant",
                    "content": reply["content"],
                    "tool_calls": tool_calls,
                }

                messages.append(assistant_message)

            
                for call in tool_calls:
                    function = call["function"]
                    name = function["name"]
                    arguments = function["arguments"]

                    tool = tools_by_name.get(name)

                    if tool is None:
                        result: Any = {
                            "error": (
                                f"unknown tool: {name}"
                            )
                        }
                    else:
                        tool_context = (
                            ToolContext.from_agent_context(
                                run_context,
                                tool_call_id=call["id"],
                                tool_name=name,
                                tool_arguments=arguments,
                                agent=agent,
                            )
                        )

                        if hooks is not None:
                            await _maybe_await(
                                hooks.on_tool_start(
                                    run_context,
                                    agent,
                                    tool,
                                )
                            )

                        result = await tool.on_invoke_tool(
                            tool_context,
                            arguments,
                        )

                        if hooks is not None:
                            await _maybe_await(
                                hooks.on_tool_end(
                                    run_context,
                                    agent,
                                    tool,
                                    result,
                                )
                            )

                    messages.append(
                        _tool_message(
                            call["id"],
                            result,
                        )
                    )

            raise RuntimeError(
                f"agent exceeded {max_turns} turns"
            )

        finally:
            _current_client.reset(token)
