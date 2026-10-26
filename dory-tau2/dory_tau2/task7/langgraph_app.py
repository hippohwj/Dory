"""dory-langgraph: the workload as ordinary LangGraph graphs that Dory runs
(dory-langgraph). Model nodes are marked {"dory": "compute"} and call
LangChain's ChatOpenAI; nodes that use the database are marked
{"dory": "db"} and run their SQL through dory_langgraph.sql_session().
Edges and routing are the graph's own code; τ² provides the prompts, the
tool schemas and the airline tools on SQL tables. Each invoke is one Dory
workflow.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from . import workload
from .context import Run

COMPUTE = frozenset({"user", "agent", "reason_flight", "reason_reservation"})


class Conversation(TypedDict, total=False):
    # Nodes return the messages they add; the reducers append them.
    agent_messages: Annotated[list[Any], operator.add]  # what the agent model sees after its system prompt
    user_messages: Annotated[list[Any], operator.add]  # what the user model sees after its system prompt
    tools: Annotated[list[dict[str, Any]], operator.add]  # each tool call with its reply, in order
    stop: bool


class UserView(TypedDict):
    """What the user node reads: its side of the conversation only, as τ²'s
    user simulator sees it. So its parents are the steps that wrote it."""

    user_messages: list[Any]


class AgentView(TypedDict):
    agent_messages: list[Any]


class Update(TypedDict, total=False):
    worker: int
    delay: float
    status: str
    facts: dict[str, Any]
    flight_decision: dict[str, Any]
    reservation_decision: dict[str, Any]
    counter: int
    output: dict[str, Any]


class LangGraphMethod:
    name = "dory-langgraph"

    def start(self, run: Run) -> None:
        import dory
        import dory_langgraph

        self.runtime = dory.DoryRuntime({"database_url": run.database_url, "tenant_id": run.tenant,
                                         **run.dory_settings()})
        self.runtime.migrate()
        self.conversation = dory_langgraph.graph(
            _conversation(run).compile(), self.runtime, name="task7")
        self.update = dory_langgraph.graph(_background(run).compile(), self.runtime, name="background")

    def stop(self) -> None:
        self.runtime.destroy()

    def is_compute(self, name: str) -> bool:
        return name in COMPUTE

    def dory_id(self, workflow_id: str) -> str:
        return workflow_id

    def foreground(self, run: Run) -> dict[str, Any]:
        from langchain_core.messages import AIMessage, HumanMessage

        start: Conversation = {
            "agent_messages": [AIMessage(workload.GREETING)],
            "user_messages": [HumanMessage(workload.GREETING)],
            "tools": [], "stop": False,
        }
        final = self.conversation.invoke(start, _config(workload.FOREGROUND))
        return {"tools": final["tools"], "termination": "user_stop"}

    def background(self, run: Run, worker: int) -> dict[str, Any]:
        start: Update = {"worker": worker, "delay": run.params.reasoning_delay}
        return self.update.invoke(start, _config(f"background-{worker}"))["output"]


def _config(workflow_id: str) -> dict[str, Any]:
    return {"configurable": {"dory_workflow_id": workflow_id}, "recursion_limit": 200}


def _conversation(run: Run) -> Any:
    from dory_langgraph import sql_session
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
    from langchain_openai import ChatOpenAI
    from langgraph.graph import END, START, StateGraph

    def model(name: str) -> ChatOpenAI:
        return ChatOpenAI(model=name, base_url=run.llm_base_url, api_key="fake", max_retries=0, timeout=120)

    agent_llm = model(workload.AGENT_MODEL).bind_tools(workload.tool_schemas())
    user_llm = model(workload.USER_MODEL)
    agent_prompt, user_prompt = workload.agent_prompt(), workload.user_prompt()
    t = run.tables

    def user(state: UserView) -> Conversation:
        said = str(user_llm.invoke([SystemMessage(user_prompt), *state["user_messages"]]).content)
        return {"user_messages": [AIMessage(said)], "agent_messages": [HumanMessage(said)],
                "stop": workload.STOP in said}

    def agent(state: AgentView) -> Conversation:
        reply = agent_llm.invoke([SystemMessage(agent_prompt), *state["agent_messages"]])
        if reply.tool_calls:
            return {"agent_messages": [reply]}
        return {"agent_messages": [reply], "user_messages": [HumanMessage(str(reply.content))]}

    def tools(state: AgentView) -> Conversation:
        call = state["agent_messages"][-1].tool_calls[0]
        result = workload.run_tool(sql_session(), t, call["name"], call["args"])
        return {"agent_messages": [ToolMessage(result["content"], tool_call_id=call["id"])],
                "tools": [{"name": call["name"], "arguments": call["args"], **result}]}

    def after_user(state: Conversation) -> str:
        return END if state["stop"] else "agent"

    def after_agent(state: Conversation) -> str:
        return "tools" if state["agent_messages"][-1].tool_calls else "user"

    builder = StateGraph(Conversation)
    builder.add_node("user", user, input_schema=UserView, metadata={"dory": "compute"})
    builder.add_node("agent", agent, input_schema=AgentView, metadata={"dory": "compute"})
    builder.add_node("tools", tools, input_schema=AgentView, metadata={"dory": "db"})
    builder.add_edge(START, "user")
    builder.add_conditional_edges("user", after_user, ["agent", END])
    builder.add_conditional_edges("agent", after_agent, ["tools", "user"])
    builder.add_edge("tools", "agent")
    return builder


def _background(run: Run) -> Any:
    from dory_langgraph import sql_session
    from langgraph.graph import END, START, StateGraph

    t = run.tables

    def read_flight(state: Update) -> Update:
        return {"status": workload.read_flight_status(sql_session(), t)}

    def reason_flight(state: Update) -> Update:
        facts = workload.flight_facts(state["status"])
        return {"flight_decision": workload.reason(state["worker"], state["delay"], facts)}

    def read_reservation(state: Update) -> Update:
        return {"facts": workload.read_reservation_facts(sql_session(), t)}

    def reason_reservation(state: Update) -> Update:
        facts = workload.reservation_facts(state["facts"])
        return {"reservation_decision": workload.reason(state["worker"], state["delay"], facts)}

    def read_counter(state: Update) -> Update:
        return {"counter": workload.read_counter(sql_session(), t, state["worker"])}

    def write_counter(state: Update) -> Update:
        workload.write_counter(sql_session(), t, state["worker"], state["counter"] + 1)
        return {"output": workload.increment(state["worker"])}

    builder = StateGraph(Update)
    steps = [("read_flight", read_flight, "db"), ("reason_flight", reason_flight, "compute"),
             ("read_reservation", read_reservation, "db"),
             ("reason_reservation", reason_reservation, "compute"),
             ("read_counter", read_counter, "db"), ("write_counter", write_counter, "db")]
    previous = START
    for name, node, kind in steps:
        builder.add_node(name, node, metadata={"dory": kind})
        builder.add_edge(previous, name)
        previous = name
    builder.add_edge(previous, END)
    return builder
