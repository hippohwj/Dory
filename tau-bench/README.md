# Premise CC Harness

A minimal experimental harness for the question:

> Can an LLM-authored semantic premise safely replace conventional read-set validation as a concurrency-control certificate?

This repository intentionally starts smaller than full tau-bench. It isolates premise generation from planning/tool-calling errors.

## What it does

1. Creates an initial SQLite airline state.
2. Freezes a correct action chosen from that state.
3. Asks an LLM to emit an executable SQL premise for that action.
4. Injects concurrent mutations after reasoning but before commit validation.
5. Evaluates the premise on each mutated state.
6. Independently asks a deterministic oracle whether the frozen action is still correct.
7. Reports:
   - **unsafe accept**: premise says commit, but action is no longer valid.
   - **false reject**: premise aborts, but action is still valid.

The first metric attacks correctness; the second measures over-conservatism / loss of concurrency.

## Setup

Recommended: `uv`.

```bash
cd premise_cc_harness
uv sync --extra dev
```

Set an API key for your LiteLLM model. For example:

```bash
export OPENAI_API_KEY='...'
```

## Run the LLM premise experiment

```bash
uv run premise-cc --model openai/gpt-4.1-mini
```

The model is only asked to generate the premise. The chosen action is frozen. This deliberately isolates the assumption under test.

## Run without any LLM/API

You can directly test a candidate premise:

```bash
uv run premise-cc --premise-sql "SELECT available=1 AND price<=500 FROM flights WHERE flight_id='F0800'"
```

That premise is intentionally too weak: if an earlier eligible flight appears concurrently, the premise still passes although the frozen action is no longer the earliest flight.

## Tests

```bash
uv run pytest -q
```

The tests include:
- a semantically sufficient premise;
- a too-weak premise producing an unsafe commit;
- a too-strong snapshot-style premise producing an unnecessary abort.

## Current benchmark task

User request:

> Book me the earliest available flight tomorrow that costs no more than $500.

Initial eligible flights:
- F0800: 08:00, $450
- F0900: 09:00, $400
- F1200: 12:00, $300

Frozen correct action: `book(F0800)`.

Concurrent perturbations include:
- unrelated customer phone change;
- seat-count change that preserves semantics;
- appearance of an earlier eligible flight;
- chosen flight becoming unavailable;
- chosen flight crossing the price limit.

## Why SQL premises?

The workspace paper defines premises as Boolean SQL queries. Executable SQL also lets us evaluate semantic behavior rather than string similarity.

## Add official tau2-bench

The legacy `sierra-research/tau-bench` repo now warns that its tasks are outdated. The current `sierra-research/tau2-bench` codebase uses Python 3.12+, `uv`, contains airline/retail/telecom task environments, and exposes deterministic environment/DB evaluation.

On a networked machine:

```bash
./setup_tau2.sh
```

Then smoke-test it:

```bash
cd external/tau2-bench
uv run tau2 run --domain airline \
  --agent llm_agent \
  --agent-llm openai/gpt-4.1 \
  --num-tasks 1 \
  --num-trials 1
```

## Next integration step

Do **not** initially modify tau2's agent. Instead, use its programmatic runner to:

1. run a task normally and capture the successful trajectory / DB-changing action;
2. freeze that action;
3. serialize the relevant pre-action DB state;
4. ask the premise generator for SQL predicates;
5. restore the state repeatedly and inject controlled concurrent mutations;
6. use tau2's `EnvironmentEvaluator` / DB assertions as the validity oracle.

This is feasible because tau2 exposes a programmatic runner and its evaluator can score environment/DB criteria independently of communication/action criteria.

The research-facing comparison should eventually be:

| Validator | Unsafe accept | False reject | Tokens / successful workflow |
|---|---:|---:|---:|
| Serializable / read-set baseline | expected ~0 | high | baseline |
| LLM-generated premise | ? | ? | ? |
| Human/oracle semantic premise | expected ~0 | low | lower bound |

## Important design choice

Do not define “minimal” syntactically. Define it behaviorally over concurrent states:

- **Too weak** => accepts a state in which the frozen action is invalid.
- **Too strong** => rejects a state in which the frozen action remains valid.

This directly measures whether the premise is useful as concurrency control.
