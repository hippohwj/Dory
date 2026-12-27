"""Tests of Dory in LangGraph.

They run on SQLite without any setup. For PostgreSQL set
DORY_TEST_DATABASE_URL to the SQLAlchemy URL of a disposable PostgreSQL 16
database (postgresql+psycopg://user:password@host:port/database); without it
those cases are skipped. Each test works in a schema and tenant of its own.
The chat model is scripted: Scripted in this process, or dory.FakeLLMServer
over HTTP.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import pytest
import sqlalchemy as sa
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

from dory import Call, Dory
from dory._protocol import Validate, _AnotherResult

DATABASE_URL = os.environ.get("DORY_TEST_DATABASE_URL")


@dataclass
class Business:
    """The business database of one test run."""

    backend: str
    url: str
    engine: sa.Engine
    prefix: str  # schema prefix of the business tables
    scoped_url: str  # url, with the test's schema first on PostgreSQL's search_path


@pytest.fixture(params=["sqlite", "postgresql"])
def business(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Business]:
    """SQLite and PostgreSQL."""
    if request.param == "sqlite":
        url = f"sqlite:///{tmp_path / 'business.sqlite'}"
        engine = sa.create_engine(url)
        try:
            yield Business("sqlite", url, engine, "", url)
        finally:
            engine.dispose()
        return
    if not DATABASE_URL:
        pytest.skip("DORY_TEST_DATABASE_URL is not set")
    engine = sa.create_engine(DATABASE_URL)
    schema = f"dory_test_{uuid.uuid4().hex[:12]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    scoped = sa.make_url(DATABASE_URL).update_query_dict({"options": f"-csearch_path={schema}"})
    try:
        yield Business(
            "postgresql", DATABASE_URL, engine, f"{schema}.", scoped.render_as_string(hide_password=False)
        )
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        engine.dispose()


@pytest.fixture
def core(business: Business) -> Iterator[Dory]:
    d = Dory(business.url)
    try:
        yield d
    finally:
        d.close()


@pytest.fixture
def tenant() -> str:
    return f"tenant-{uuid.uuid4().hex[:8]}"


@pytest.fixture
def glue_code_in_v(monkeypatch: pytest.MonkeyPatch) -> None:
    """V runs the graph, as when a Data call returned something else there; it
    skips it otherwise. For the tests of what happens there."""

    def another_result(self: Validate) -> Any:
        raise _AnotherResult

    monkeypatch.setattr(Validate, "run_calls", another_result)


# --- Dory's DEBUG events --------------------------------------------------------


class Events(logging.Handler):
    """The DEBUG events Dory logged ("Dory <workflow ID> <event>")."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())

    def of(self, workflow_id: str) -> list[str]:
        """The events of one workflow, without the prefix."""
        prefix = f"Dory {workflow_id} "
        return [x[len(prefix) :] for x in self.lines if x.startswith(prefix)]

    def workflows(self) -> list[str]:
        """The IDs of the workflows that ran, in order."""
        return [x.split(" ")[1] for x in self.lines if x.endswith(" SPECULATE run the function")]


def in_order(events: list[str], expected: list[str]) -> bool:
    """Whether events has events that start with each expected text, in order."""
    found = iter(events)
    return all(any(e.startswith(x) for e in found) for x in expected)


@pytest.fixture
def events() -> Iterator[Events]:
    logger = logging.getLogger("dory")
    handler, level = Events(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)


# --- a chat model without a server --------------------------------------------------


class Scripted(BaseChatModel):
    """A chat model that answers with a function of the messages: text, or the
    tool calls [(name, arguments), ...]. It keeps what it was asked."""

    answer: Callable[[list[BaseMessage]], Any] = Field(exclude=True)
    asked: list[list[BaseMessage]] = Field(default_factory=list, exclude=True)
    tools_told: list[Any] = Field(default_factory=list, exclude=True)
    threads: list[int] = Field(default_factory=list, exclude=True)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self.bind(tools=[convert_to_openai_tool(tool) for tool in tools], **kwargs)

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        self.asked.append(list(messages))
        self.tools_told.append(kwargs.get("tools"))
        self.threads.append(threading.get_ident())
        said = self.answer(messages)
        calls = [] if isinstance(said, str) else said
        message = AIMessage(
            said if isinstance(said, str) else "",
            tool_calls=[
                {"name": name, "args": args, "id": f"call-{len(self.asked)}-{n}"}
                for n, (name, args) in enumerate(calls)
            ],
            usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


# --- a durable framework --------------------------------------------------------------


class Crash(BaseException):
    """The process ends here."""


class Framework:
    """One workflow of a durable framework: its steps' results, by position,
    kept through JSON as a real one would."""

    def __init__(self) -> None:
        self.recorded: dict[int, str] = {}
        self.executed: list[str] = []  # by the execution in progress
        self.crash_at: Optional[int] = None

    def step(self, call: Call, execute: Callable[[], Any]) -> Any:
        if call.position == self.crash_at:
            self.crash_at = None
            raise Crash
        found = self.recorded.get(call.position)
        if found is not None and json.loads(found)["digest"] == call.digest:
            return json.loads(found)["result"]
        self.executed.append(str(call))
        result = execute()
        self.recorded[call.position] = json.dumps({"digest": call.digest, "result": result})
        return result
