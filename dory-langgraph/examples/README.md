# Running the refund example on PostgreSQL

`refund_agent.py` is the refund agent of design §5, the case of DBOS's reliable-refunds-langchain demo, written as a LangGraph graph that Dory runs. `../../dory-dbos/examples/` has the same agent written for DBOS; the case and the model are the same. This page runs it on PostgreSQL and shows what to look at.

## The graph

Each invoke refunds an order and keeps each customer's refunds within 50000 cents:

| Call | Kind | Node | What it does |
| --- | --- | --- | --- |
| 0 | Data call | `read_order` | reads the order: customer `c-17`, 40000 cents |
| 1 | Reason call | `propose_refund` | asks the model for a refund amount |
| 2 | Data call | `create_refund` | inserts the refund under the workflow ID |
| 3 | Data call | `read_refund_total` | sums the customer's refunds, this one included |
| 4 | Reason call | `review_refund` | asks the model to review the amount against the 50000 cap |
| | workflow code | `apply_cap` | enforces the cap in code, whatever the model answered |
| 5 | Data call | `adjust_refund` | writes the lower amount, only when it changed (a conditional edge) |

The graph is LangGraph's, and `build` takes the model and the engine. Three things make an invoke a Dory workflow. The functions that use the business database are marked `@db_step`; here they are nodes, and each keeps its own `Session(engine)`. The model is wrapped once, `dory_langgraph.model(ChatOpenAI(...))`, and the nodes call it as before. And the script invokes `dory_langgraph.graph(compiled, engine)` in place of the compiled graph. Every other node, edge and routing function is workflow code, which runs again in every run of the graph.

A model call's request is what the node sends to the model: Dory asks the model again only when that changed. The two model nodes have a `retry_policy` (3 tries): an API error, such as a rate limit, is tried again inside the Reason call, and a reply in another format makes the node run again.

By default the script starts a fake model server in its own process, `dory.FakeLLMServer`, which answers after 0.5 to 1.5 seconds with the answers of `refund_model.py`: the order's amount as the proposal, and a review that keeps the customer's refunds within the cap. "Use a real model" below switches to a model of your own.

## What you need

- Python 3.10 or later, and `psql`.
- PostgreSQL (tested with 16).

Run the commands below from the AoDAgents repository root, with these connection settings. `psql` and the example both read them (the password may also be in `~/.pgpass`), so the example needs no URL:

```bash
export PGHOST=db.example.com PGPORT=5432 PGUSER=dory PGPASSWORD='...'
```

## 1. Install

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e dory-core -e toolspec -e dory-langgraph   # the Dory runtime and its LangGraph adapter (LangGraph 1.2)
pip install langchain-openai                             # the model client
```

## 2. Create the business database

```bash
psql -d postgres -c "CREATE DATABASE refund_demo"
```

The example uses `refund_demo` by default (`postgresql+psycopg:///refund_demo`: the server and user come from the variables above). It holds the example's tables (`orders`, `refunds`) and Dory's row for each committed workflow (`dory_meta.completion`). To use another database, set `DORY_DATABASE_URL` to its SQLAlchemy URL, for example `postgresql+psycopg://dory@db.example.com:5432/other_db`. A SQLite file (`sqlite:///refund_business.sqlite`) works too, but only for tests.

## 3. Run the graph

```bash
cd dory-langgraph/examples
DORY_LOG_LEVEL=DEBUG python refund_agent.py
```

The last line is the result, `{'amount_cents': 40000}`. The script creates the tables and order `o-42` if they are missing, and invokes the graph on thread `refund-thread-1`. `DORY_LOG_LEVEL` is the level of the `dory` logger; at DEBUG it logs what Dory did:

```text
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE run the function
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE run outside V 0:read_order: {"order":{"amount_cents":40000,"customer_id":"c-17"}}
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE execute 1:propose_refund
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE result 1:propose_refund: {"generations":[{"info":{"finish_reason":"stop","logprobs":null},"message":{"$t":"obj","k":"langgraph.message","v":{"...
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE early check 2:create_refund: 1 calls match
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE run outside V 2:create_refund: {}
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE early check 3:read_refund_total: 1 calls match
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE run outside V 3:read_refund_total: {"total_cents":40000}
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE execute 4:review_refund
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE result 4:review_refund: {"generations":[{"info":{"finish_reason":"stop","logprobs":null},"message":{"$t":"obj","k":"langgraph.message","v":{"...
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE trace complete
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE begin V
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 0:read_order
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE take recorded output 1:propose_refund
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 2:create_refund
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 3:read_refund_total
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE take recorded output 4:review_refund
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 5:dory.complete
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE commit
Dory refund-thread-1/start/05128dd305c23b16 committed in attempt 1
```

The workflow ID is the thread, the checkpoint the run started from (`start`: the thread had none) and a digest of the input. The number before a name is the call's position. A Data call is named after its function and a model call after its node; a model call's result is the whole response. The two phases are:

- **Speculate** (`SPECULATE`) runs the graph outside V. Each db node runs in a SERIALIZABLE transaction that first runs the earlier db nodes again, so call 3 sees the refund of call 2; the transaction is then rolled back. Dory also compares what the earlier ones return with the first time (`early check`). Each model node asks the model once.
- **Validate** (`VALIDATE`) runs the graph again in V, a single SERIALIZABLE transaction. The db nodes run in V, and a model call whose request is the recorded one takes the recorded response without asking the model. Every request is the same, so V commits the refund. The last call, `dory.complete`, is Dory's own: it records the workflow's output in the same transaction. Then the thread gets one checkpoint: the committed state.

## 4. Look at the outcome

```bash
psql -d refund_demo -c "SELECT * FROM refunds"
psql -d refund_demo -c "SELECT tenant_id, workflow_id, name, status FROM dory_meta.completion"
```

```
              workflow_id               | customer_id | amount_cents
----------------------------------------+-------------+--------------
 refund-thread-1/start/05128dd305c23b16 | c-17        |        40000

 tenant_id |              workflow_id               |     name     | status
-----------+----------------------------------------+--------------+---------
 shop      | refund-thread-1/start/05128dd305c23b16 | refund_agent | SUCCESS
```

The row in `dory_meta.completion` was written in V, so it is there exactly when the refund is. Its column `output` holds the committed state, in LangGraph's serialization.

If you run the script again, it prints the same result and runs nothing. The script's checkpointer is in memory, so the new process again starts the thread with no checkpoint, and the same input gives the same workflow ID: Dory finds its row in `dory_meta.completion` and returns the recorded output. With a checkpointer that keeps the thread, a second invoke would start from the committed checkpoint instead, and be the thread's next turn: a new workflow.

## 5. A concurrent refund: a changed request, repair

The script runs one graph at a time, so nothing it read ever changes. `tests/test_example.py` runs the same graph while another workflow commits a refund of 30000 for the same customer during the first review. It needs pytest and a disposable database; each test creates and drops a schema of its own there:

```bash
pip install pytest pytest-timeout
psql -d postgres -c "CREATE DATABASE dory_test"
cd dory-langgraph
DORY_TEST_DATABASE_URL=postgresql+psycopg://dory@db.example.com:5432/dory_test \
  python -m pytest -q tests/test_example.py -k "concurrent and postgresql" \
  -o log_cli=true -o log_cli_level=DEBUG -o "log_cli_format=%(message)s"
```

The Dory lines:

```text
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE run outside V 3:read_refund_total: {"total_cents":40000}
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE execute 4:review_refund
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE result 4:review_refund: {"generations":[{"info":{"finish_reason":"stop","logprobs":null},"message":{"$t":"obj","k":"langgraph.message","v":{"...
Dory refund-thread-1/start/05128dd305c23b16 SPECULATE trace complete
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE begin V
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 0:read_order
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE take recorded output 1:propose_refund
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 2:create_refund
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 3:read_refund_total
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE changed 3:read_refund_total: recorded {"total_cents":40000}, now {"total_cents":70000}
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE request changed 4:review_refund: recorded ...unds_total_cents\": 40000}","type":"human"}],"model":{"confi..., now ...unds_total_cents\": 70000}","type":"human"}],"model":{"confi...
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE deviation at call 4: roll back V
Dory refund-thread-1/start/05128dd305c23b16 REPAIR run the function from call 4
Dory refund-thread-1/start/05128dd305c23b16 REPAIR claim 0:read_order
Dory refund-thread-1/start/05128dd305c23b16 REPAIR claim 1:propose_refund
Dory refund-thread-1/start/05128dd305c23b16 REPAIR claim 2:create_refund
Dory refund-thread-1/start/05128dd305c23b16 REPAIR claim 3:read_refund_total
Dory refund-thread-1/start/05128dd305c23b16 REPAIR execute 4:review_refund
Dory refund-thread-1/start/05128dd305c23b16 REPAIR result 4:review_refund: {"generations":[{"info":{"finish_reason":"stop","logprobs":null},"message":{"$t":"obj","k":"langgraph.message","v":{"...
Dory refund-thread-1/start/05128dd305c23b16 REPAIR early check 5:adjust_refund: 3 calls match
Dory refund-thread-1/start/05128dd305c23b16 REPAIR run outside V 5:adjust_refund: {}
Dory refund-thread-1/start/05128dd305c23b16 REPAIR trace complete
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE begin V
...
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 5:adjust_refund
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE run in V 6:dory.complete
Dory refund-thread-1/start/05128dd305c23b16 VALIDATE commit
Dory refund-thread-1/start/05128dd305c23b16 committed in attempt 2
```

In V, `read_refund_total` reads 70000 instead of 40000. That alone decides nothing: V has the current value. But the total is in the request of `review_refund`, so that request is another one, and V is rolled back before the model is asked. Repair runs the graph again outside V: calls 0 to 3 keep the results they had in V, the review is asked with the new total and lowers the refund to 20000, `apply_cap` keeps it, the conditional edge takes the other branch and `adjust_refund` writes it. In the second V every request is the recorded one, and it commits. The customer's refunds are now 20000 and 30000, 50000 in all; the proposal was asked once and the review twice.

Here the review is the run's last model call and no db node follows it, so the change is found in V. When a db node follows, Dory finds the change before that node runs (`early check`) and repairs at once.

## Start over

```bash
psql -d postgres -c "DROP DATABASE refund_demo"
```

Then repeat step 2. `dory_meta.completion` in the business database remembers the workflow, so dropping the tables alone is not enough.

## Use a real model

Point the script at any OpenAI-compatible chat completions API with these variables; the fake server is then not started:

| Variable | Meaning | Default |
| --- | --- | --- |
| `DORY_LLM_BASE_URL` | the API's base URL, for example `https://api.openai.com/v1` or a local vLLM server | OpenAI's |
| `DORY_LLM_API_KEY` | the API key (`OPENAI_API_KEY` works too) | none |
| `DORY_LLM_MODEL` | the model name | `gpt-5.4-mini` |
| `DORY_FAKE_LLM_LATENCY` | the fake server's latency range in seconds, `low,high` | `0.5,1.5` |

Start over first: the same thread and input return the recorded outcome without asking the model.

## Checked by the tests

`tests/test_example.py` runs the script as steps 3 and 4 do, in new processes, against the fake model server with a short latency, with `DORY_DATABASE_URL` set to a SQLite file and, with `DORY_TEST_DATABASE_URL`, to a new PostgreSQL database that it drops afterwards (the role must be allowed to create databases). It checks what the script prints, the Dory events and the refunds, and on PostgreSQL also `dory_meta.completion` and the second run. It also runs the concurrent refund of step 5.
