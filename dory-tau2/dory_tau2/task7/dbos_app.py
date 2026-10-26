"""dory-dbos: the workload as an ordinary DBOS application with Dory on
(dory-dbos). Each workflow is @DBOS.workflow(dory=True); model calls are
@DBOS.step(dory=True) steps that call the OpenAI client, SQL runs in
@ds.transaction() functions through ds.sql_session(). The conversation loop
is the workflow's own code; τ² provides the prompts, the tool schemas and the
airline tools on SQL tables.

DBOS gets a system database of its own for the run, dropped afterwards.
"""

from __future__ import annotations

import json
from typing import Any

import sqlalchemy as sa

from . import workload
from .context import Run

COMPUTE = frozenset({"user_turn", "agent_turn", "reason_flight", "reason_reservation"})


class DbosMethod:
    name = "dory-dbos"

    def start(self, run: Run) -> None:
        from dbos import DBOS, SetWorkflowID, SQLAlchemyDatasource
        from openai import OpenAI

        url = self.business_url = sa.engine.make_url(run.database_url)
        self.system_url = url.set(database=f"{url.database}_{run.namespace}_sys")
        DBOS.destroy(destroy_registry=True)
        DBOS(config={
            "name": "tau2-task7",
            "system_database_url": self.system_url.render_as_string(hide_password=False),
            "log_level": "WARNING",
            "dory": {"database_url": run.database_url, "tenant_id": run.tenant, **run.dory_settings()},  # type: ignore[typeddict-item]
        })
        ds = SQLAlchemyDatasource.create(run.database_url)
        llm = OpenAI(base_url=run.llm_base_url, api_key="fake", max_retries=0, timeout=120)
        t, p = run.tables, run.params
        agent_prompt, user_prompt, schemas = workload.agent_prompt(), workload.user_prompt(), workload.tool_schemas()

        # --- the foreground: a conversation between two models and the tools --------

        @DBOS.step(dory=True)
        def user_turn(model: str, messages: list[dict[str, Any]]) -> str:
            reply = llm.chat.completions.create(model=model, messages=messages)
            return reply.choices[0].message.content or ""

        @DBOS.step(dory=True)
        def agent_turn(model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
            message = llm.chat.completions.create(model=model, messages=messages, tools=tools).choices[0].message
            calls = [{"id": c.id, "name": c.function.name, "arguments": json.loads(c.function.arguments)}
                     for c in message.tool_calls or ()]
            return {"content": message.content, "tool_calls": calls}

        @ds.transaction()
        def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return workload.run_tool(ds.sql_session(), t, name, arguments)

        @DBOS.workflow(dory=True)
        def task7(agent_model: str, user_model: str) -> dict[str, Any]:
            agent_messages = [{"role": "system", "content": agent_prompt},
                              {"role": "assistant", "content": workload.GREETING}]
            user_messages = [{"role": "system", "content": user_prompt},
                             {"role": "user", "content": workload.GREETING}]
            tools: list[dict[str, Any]] = []
            for _ in range(p.max_steps):
                said = user_turn(user_model, user_messages)
                user_messages.append({"role": "assistant", "content": said})
                if workload.STOP in said:
                    return {"tools": tools, "termination": "user_stop"}
                agent_messages.append({"role": "user", "content": said})
                while True:  # the agent answers the user after its tool calls
                    reply = agent_turn(agent_model, agent_messages, schemas)
                    if not reply["tool_calls"]:
                        agent_messages.append({"role": "assistant", "content": reply["content"]})
                        user_messages.append({"role": "user", "content": reply["content"]})
                        break
                    call = reply["tool_calls"][0]
                    agent_messages.append({"role": "assistant", "content": None, "tool_calls": [{
                        "id": call["id"], "type": "function",
                        "function": {"name": call["name"], "arguments": json.dumps(call["arguments"])}}]})
                    result = call_tool(call["name"], call["arguments"])
                    agent_messages.append({"role": "tool", "tool_call_id": call["id"], "content": result["content"]})
                    tools.append({"name": call["name"], "arguments": call["arguments"], **result})
            raise RuntimeError("conversation step limit exceeded")

        # --- the background: two reasoning stages, then a counter plus one -----------

        @ds.transaction()
        def read_flight() -> str:
            return workload.read_flight_status(ds.sql_session(), t)

        @ds.transaction()
        def read_reservation() -> dict[str, Any]:
            return workload.read_reservation_facts(ds.sql_session(), t)

        @ds.transaction()
        def read_counter(worker: int) -> int:
            return workload.read_counter(ds.sql_session(), t, worker)

        @ds.transaction()
        def write_counter(worker: int, value: int) -> None:
            workload.write_counter(ds.sql_session(), t, worker, value)

        @DBOS.step(dory=True)
        def reason_flight(worker: int, delay: float, facts: dict[str, Any]) -> dict[str, Any]:
            return workload.reason(worker, delay, facts)

        @DBOS.step(dory=True)
        def reason_reservation(worker: int, delay: float, facts: dict[str, Any]) -> dict[str, Any]:
            return workload.reason(worker, delay, facts)

        @DBOS.workflow(dory=True)
        def background(worker: int, delay: float) -> dict[str, Any]:
            status = read_flight()
            reason_flight(worker, delay, workload.flight_facts(status))
            facts = read_reservation()
            reason_reservation(worker, delay, workload.reservation_facts(facts))
            current = read_counter(worker)
            write_counter(worker, current + 1)
            return workload.increment(worker)

        self._task7, self._background, self._set_id = task7, background, SetWorkflowID
        self._dbos = DBOS
        DBOS.launch()

    def stop(self) -> None:
        self._dbos.destroy(destroy_registry=True)
        engine = sa.create_engine(self.business_url, isolation_level="AUTOCOMMIT")
        try:
            with engine.connect() as conn:
                conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{self.system_url.database}" WITH (FORCE)'))
        finally:
            engine.dispose()

    def is_compute(self, name: str) -> bool:
        return name in COMPUTE

    def dory_id(self, workflow_id: str) -> str:
        return workflow_id

    def foreground(self, run: Run) -> dict[str, Any]:
        with self._set_id(workload.FOREGROUND):
            return self._task7(workload.AGENT_MODEL, workload.USER_MODEL)

    def background(self, run: Run, worker: int) -> dict[str, Any]:
        with self._set_id(f"background-{worker}"):
            return self._background(worker, run.params.reasoning_delay)
