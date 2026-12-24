# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this workspace is

A design-and-feasibility workspace for **Dory** (called AoD until 2026-10-21; older files, the HTML page and the design history keep that name): speculative agent execution over PostgreSQL (prepare in a private workspace, validate in one real SERIALIZABLE transaction, reuse LLM results whose complete inputs are unchanged). The top level is **not** a git repository. It holds several independent pieces:

| Path | Role |
|---|---|
| `AoD inside DBOS.html` | Read-only 30-minute design-review page: AoD built *into* the Python DBOS SDK. Best single overview of the concept. |
| `docs/*.docx` | Successive design documents in Simplified Chinese. Lineage: Driver v0.1 → JDBC v0.2 → JDBC SDK v0.3–v0.6 → `AoD_Task_Replay_Design_v1.0.docx`. These are build outputs; don't hand-edit them. The current design is **1.7**, and it lives only in the Claude Doc (see Document build pipeline). |
| `.aod-review/document/` | Python scripts that generate the docx files, plus rendered PDF/PNG page review folders (`jdbc-v0X-{render,final,release}`) and QA records. |
| `feasibility/test_dbos_aod.py` | pytest probes that check AoD's assumptions against the **unmodified** DBOS SDK. `results*.xml` / `results.json` are recorded runs. |
| `dbos-transact-py/` | Upstream `dbos-inc/dbos-transact-py` checkout (own git repo, pinned at `61426cb`, `3.2.0-9`). |
| `sites/aod-design-reader/` | Buildless static HTML reader generated from the current docx (own git repo). |

The two designs differ. The HTML page targets Python DBOS and includes **in-place repair** with a V write mirror. v0.6 is a single JVM SDK (AoD Client + AoD JDBC, Java 17+, PostgreSQL 16, pgJDBC unmodified). It **removes** in-place repair, the V mirror and cross-rollback result sets: a memo miss rolls back V, computes, then reruns the whole validation. It also reduces the core tables to 3. 1.x is Python-only (the user dropped the JVM binding on 2026-10-18; don't add Java back) and replays steps. Since 1.5 AoD is built into a modified DBOS SDK, vendored as AoDAgents/dory-dbos. Since 2026-10-21 it is called Dory in the code (`dory-core/`, `dory-dbos/`, `Dory*` classes, `dory=True`, DBOSConfig `"dory"`, `dory_meta`) and in the diagrams doc; the detailed design and review edition take the name at 1.8. A Dory workflow is a `@DBOS.workflow(dory=True)` workflow; since 2026-12-24 DBOS records each step Dory completes outside V in `operation_outputs`, and a recovery takes those results (`dory/_records.py`; until then it wrote no step checkpoints). Since 2026-10-20 (code and the diagrams doc; the detailed design and review edition follow at 1.8) the Dory core imports nothing from DBOS (since 2026-10-22 it is the standalone `dory` package, `AoDAgents/dory-core`, and DBOS keeps only `dbos/_dory_adapter.py`): its interface (`_runtime.py`) takes only plain values and Dory types (`DoryRuntime.run(workflow_id, execution_id, name, function, args, kwargs, options)`, `run_db_step`, `run_compute_step`, `in_attempt`, `refuse`), the current attempt lives in a Dory context variable, and only `dbos/_dory_adapter.py` converts DBOS's data (`_workflow_body`, `SQLAlchemyDatasource.run_tx_step`, the `@DBOS.step` wrapper and `run_step`, the function-id setter all call it). The Dory core calls the two step kinds db step and compute step (`StepKind.DB`/`COMPUTE`) and the execution token execution_id (DBOS passes its `owner_xid`). Since 1.6 the docs and code use DBOS's terms (workflow, transaction, step, attempt; not request, task or round). Since 1.7 (2026-10-20) the code, the detailed design, the review edition and the diagrams doc ("AoD in DBOS", since 2026-10-22 "Dory in Agent Workflows") all call the per-attempt record of step calls the memo; trace, step outputs and trace_no are gone. The worked example is DBOS's official `reliable-refunds-langchain` demo. Since 2026-10-22 LangGraph hosts Dory beside DBOS, directly through its own adapter (`AoDAgents/dory-langgraph`, package `dory_langgraph`; never layered on DBOS): one invoke of a wrapped compiled StateGraph is one Dory workflow, nodes marked `{"dory": "db"}`/`{"dory": "compute"}` are its steps, a super-step's nodes run one at a time, and the thread gets one checkpoint after the commit. Since 2026-11-22 the OpenAI Agents SDK hosts Dory too, through an adapter of its own (`AoDAgents/dory-openai-agents`, package `dory_openai_agents`; the SDK unchanged). Since 2026-11-29 it follows the pattern of DBOS's own `dbos-openai-agents` (the user had the design written first, as a tab of the diagrams doc, after a colleague's review, then had it implemented): an application makes a `DoryRunner(engine)` for its business database and calls its `run` in place of the SDK's `Runner.run`, and marks the tools that use that database `@db_step`, under `@function_tool`; the rest stays the SDK's (`Agent`, `@function_tool`, the SDK's `RunConfig` and `RunResult`, SQLAlchemy's own sessions in the tools), with no Dory runtime of the application's own and nothing replaced in the process's SDK. One run is one Dory workflow from its start to its final output: every model call is a compute step, a call of a marked tool a db step, and any other function tool (an MCP server's and an agent run as a tool among them) a compute step that the SDK runs; a turn's tool calls run one at a time, and a session gets the run's items once after the commit. A tool that is not a db tool has acted before the commit, and an agent that a guardrail or a hook runs is workflow code, not steps. Until 2026-11-29 a run said that Dory runs it with `Runner.run`'s `run_config` (`dory_openai_agents.RunConfig`, the user's choice of 2026-11-24), only its database work was a workflow (from the first db tool call until the model asked for no db tool), and Dory handed the run back to the SDK there; that entry is gone. The user rejected an MCP gateway mode. An attempt runs prepare (the workflow function runs outside V; each transaction runs in a new SERIALIZABLE database transaction (every business transaction AoD opens is SERIALIZABLE) that first re-executes this run's earlier transactions and is then rolled back, so it reads its own writes but never commits; @DBOS.step executes outside any transaction), then validate. Since 2026-12-24 (branch `dory-core-observational-equivalence`, after the paper's Section 3; `AoDAgents/.claude/CLAUDE.md`, "Requests decide whether V commits") validate runs the workflow function again inside V: the transactions execute in V, a compute step takes its recorded output as long as its request is the same byte for byte, and V commits when the function returns. At the first compute step whose request changed V is rolled back and repair runs the function outside V: the calls before that step take what they had in V, the transactions from there on run again, and a compute step whose request is the recorded one at its position keeps its output; then validate runs again. What the transactions returned is not compared, lineage (2026-10-24 to 2026-12-24) is gone, and an execution makes one attempt. The design documents still describe the protocol before that: V replayed the transactions and compared their results, and lineage decided what repair ran again. The memo (`Memo`, in process memory only; `aod_meta.memo` is gone since 2026-10-21) has one entry per step_id with no versions: each run outside V writes it anew, and a call is compared only with the old entry at its position (prepare takes recorded outputs only after a crash, from the host's records). Stale executions are fenced with the execution ID, DBOS's `owner_xid` (no lease). No overlay, no SQL parsing. The local write buffer (one never-committed transaction kept open between calls, so earlier transactions need not be re-executed) is only an optional optimization, design §4.10, and is not implemented; the code runs these transactions with `DatabaseBinding.run_outside_v`. 1.x's repair is not the HTML page's mirror-based in-place repair. When you answer about "the design", say which one you mean.

## Commands

All commands run from the workspace root unless noted.

### Feasibility probes

They need a disposable PostgreSQL 16 database; its connection settings are hard-coded in the test file.

```bash
python -m pytest -q feasibility/test_dbos_aod.py
python -m pytest -q feasibility/test_dbos_aod.py -k test_refund_prepare_repair_validate_and_lost_commit_ack   # single test
```

The DBOS system database defaults to a temp SQLite file. Set `AOD_PROBE_SYSTEM_DATABASE_URL` to a PostgreSQL URL to repeat the run with a Postgres system DB. `results.xml` is the SQLite run and `results-postgres.xml` the Postgres run. `results.json` summarizes both, and no script that generates it is checked in.

### Dory tests (`AoDAgents/dory-dbos/tests/`, `AoDAgents/dory-langgraph/tests/`, `AoDAgents/dory-openai-agents/tests/`)

The core (`AoDAgents/dory-core`) is tested through its hosts. The same commands run from `AoDAgents/dory-langgraph` (LangGraph 1.2; `tests/test_graph.py` covers the adapter, `tests/test_example.py` its refund example) and from `AoDAgents/dory-openai-agents` (openai-agents 0.24 or 0.25; `tests/test_runner.py` and `tests/test_application.py` cover the adapter on PostgreSQL, SQL Server (`DORY_TEST_MSSQL_URL`) and SQLite, `tests/test_run_in_v.py` the run of the SDK's loop in V, `tests/test_mssql.py` what only SQL Server shows, `tests/test_example.py` its refund example). For DBOS:

```bash
cd AoDAgents/dory-dbos
PYTHONPATH=$PWD python -m pytest -q tests                                        # SQLite only; the PostgreSQL tests skip
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB PYTHONPATH=$PWD python -m pytest -q tests
```

`PYTHONPATH` makes the vendored `dbos` shadow an installed upstream one; the `dory` package must be importable too (`pip install -e ../dory-core`, or add `../dory-core` to `PYTHONPATH`). `DORY_LOG_LEVEL=DEBUG` (tests and examples) shows Dory's DEBUG events, one line each starting with `Dory <workflow ID>`. `AoDAgents/dory-dbos/examples/README.md` runs the refund example on PostgreSQL step by step. `test_savepoint_ssi.py` is the design §4.8 savepoint probe, `test_workflow_status.py` covers `dory_meta.workflow_status`, `test_refund.py` runs the refund example (SQLite and PostgreSQL), `test_lineage.py` (of the protocol before 2026-12-24, not adapted) step lineage (parents from where a call's arguments came from and the previous db step, a step keeping the lineage plain code loses, tracked small ints and strs, what validate skips and repair claims, reuse of an unchanged compute step), `test_examples.py` runs the example scripts in new processes as `examples/README.md` does (SQLite, and two new PostgreSQL databases, so the role needs CREATEDB), `test_resolving.py` covers an unknown commit or rollback outcome (§8.5: RESOLVING, ending a lost V's session, and DBOS running the workflow again), `test_controlled_session.py` the controlled session of a db step (Appendix A.3), `test_projection.py` the LangChain projection rules (§7.2; skipped without `langchain-core`), `test_parallel.py` async Dory workflows and parallel groups (§3.3), `test_recovery.py` recovery after a crash (going on from the steps DBOS recorded), `test_failures.py` Dory's own failures caught by the workflow function, compute step errors and budgets, a cancel just before Dory takes the workflow, and a second execution waiting for the first, `test_settings.py` unknown settings and the business database engine (its PostgreSQL defaults, `engine_kwargs`, URL parameters, a pool class of its own), `test_versions.py` `@DBOS.step(dory=True)` and the optional contract version (a digest of the step's code by default), and `test_fake_llm.py` `dory.FakeLLMServer` (an OpenAI-compatible fake model server) and `ChatOpenAI` in compute steps (needs `langchain-openai`). Shared fixtures (`business`, `pg_business`, `dbos`, `pg_dbos`) are in `conftest.py`. Every other PostgreSQL test uses its own schema and tenant, so a shared disposable database works.

### DBOS SDK (`dbos-transact-py/`)

See `dbos-transact-py/DEVELOPING.md`. It uses `pdm`.

```bash
cd dbos-transact-py
pdm install && pdm run pre-commit install        # black + isort
pdm run pytest tests                              # needs Postgres on localhost:5432, PGPASSWORD (default "dbos")
pdm run pytest tests/test_dbos.py::test_name      # single test
DBOS_DATABASE=SQLITE pdm run pytest tests         # SQLite system DB variant
pdm run mypy .                                    # strict
pdm run pyright tests -p pyrightconfig.test.json
```

### Design documents

```bash
python3 .aod-review/document/build_design_v10.py  # writes docs/AoD_Task_Replay_Design_v1.0.docx from v10-source/*.md
python3 .aod-review/document/build_design.py      # writes docs/AoD_PostgreSQL_JDBC_SDK_Design_v0.6.docx
python3 .aod-review/document/build_review.py      # writes docs/AoD_Design_Review_v1.5.docx from review-source/s00.md (needs fig1–4 PNGs first)
```

This needs `python-docx` and Pillow, plus the Noto Sans CJK fonts. `pdftoppm` rasterizes PDFs into page PNGs.

### Design reader site

```bash
cd sites/aod-design-reader && python3 build_reader.py   # regenerates dist/ and content-verification.json
```

## Architecture notes

### AoD execution model (shared by both designs)

- **Two business sessions per request.** **W** (workspace) is autocommit. Temp views overlay the live tables, and writes go to private `pg_temp` delta tables, so W never flushes to the real tables. **V** (validation) is one SERIALIZABLE transaction over the real tables. They are two physical connections because temp objects and transactions are per-session.
- **Step contracts.** `db` steps (SQL plus deterministic logic) are always re-executed and never replayed from checkpoints. `compute` steps (LLM calls) declare closed inputs and a version, and are reused from a memo keyed by canonical JSON of their complete inputs. Plain workflow code simply reruns.
- **Rounds.** PREPARE runs on W. VALIDATE reruns the body from the top on V. A compute memo miss during VALIDATE rolls back V before any model call; no LLM call ever runs while V is open. Only a round that stays in VALIDATE through COMMIT completes the request. The commit receipt is written inside the same V transaction, which makes it atomic with the business writes and lets a retry detect a lost commit acknowledgement.
- PostgreSQL SSI does the conflict detection (40001/40P01 → new validation within the retry budget). The agent process parses no SQL predicates.

### How the Python design maps onto DBOS internals

To find a mechanism, start in these files (`dbos-transact-py/dbos/`):

- `_core.py`: step dispatch (`decorate_step` → `invoke_step` → `check_existing_result`, which replays **by position** keyed by `(workflow_uuid, function_id)`), child workflows (`create_start_workflow_child`, `init_child_workflow`), and recovery (`execute_dequeued_workflow`).
- `_context.py`: `DBOSContext`. `snapshot_step_ctx` decides what a nested step inherits (today it does not carry an `aod` field or `sync_ds_session`).
- `_datasource.py`: `sql_session()` returns `ctx.sync_ds_session`. Also here: `run_tx_step`, the `datasource_outputs` receipt (`_record_result` / `_check_execution` / `_delete_checkpoints`), and `_still_owns` executor fencing. `_datasource_postgres.py` holds `_is_postgres_serialization_error`.
- `_schemas/system_database.py` (`operation_outputs`, `workflow_status`) and `_schemas/datasource_database.py` (`datasource_outputs`), with migrations in `_migration.py` / `_datasource_migration.py`.

### Feasibility test conventions

- The probes deliberately import **private** DBOS symbols (`_StepAlreadyRecorded`, `_still_owns`, `_record_result`, `execute_dequeued_workflow`, `SystemSchema`, …). Upstream refactors break them first.
- `results.json` records `sdk_worktree_clean: true` at the pinned commit. Don't edit `dbos-transact-py/` while gathering feasibility evidence. Upgrading the SDK invalidates the recorded results until you rerun them.
- `Overlay` hand-builds the W/V temp view, delta/mirror tables and INSTEAD OF triggers for a single `refunds` table, inside a per-instance `aod_probe_<hex>` schema. Its `close()` drops the temp views and then **invalidates** the pooled connections. Temp objects survive a pooled `Connection.close()`, so new overlay code must clean up the same way.
- Model calls are deterministic stubs. Crashes are fault-injected (`LostCommitAcknowledgement`, `reexecute`), not real worker kills. There are no performance measurements. Don't present these results as validation of the v0.6 JVM SDK.

### Document build pipeline

- 1.x's working copy lives in `.aod-review/document/v10-source/s00.md`–`s11.md`: s00 is the summary, s01–s08 are chapters 1–8 (design), s09 is Appendix A (all usage constraints: task contracts, SQL scope, controlled-session methods, framework limits), and s10/s11 are appendices B (tables) and C (evidence). Keep constraints in Appendix A and the design in the main chapters. Bump the version (doc title heading and doc/tab name) on every revision; it is 1.7 as of 2026-10-20 (1.4 answered Wenjie Hu's review: two-level architecture in ch2, prepare/validate/repair as the phase names, AoD transaction = the whole agent workflow, no external services assumed; 1.5 moved AoD inside DBOS, rewriting ch2, ch5, ch6 and Appendix A.4; 1.6 answered his second review: the prepare → validate ⇄ repair lifecycle, DBOS terms, step outputs, owner_xid, and per-phase sequence figures 5–7 in 4.2–4.4; 1.7 answered hippo's comments on the diagrams doc: the memo (one entry per step_id, overwritten, no versions) replaces trace and step outputs (ch7 is now "7 memo", Appendix B has aod_meta.memo), and every business transaction AoD opens is SERIALIZABLE. The review edition follows the same versions, with figures copied from the detailed design). The artifact's own title (browser tab, Artifacts gallery) was fixed at creation and does not follow the doc rename; the Artifact tool can't change it without publishing a file into the doc, which the Docs type forbids, so ask the user to rename it in the UI. Its deliverable is the shared Claude Doc (https://claude.ai/code/artifact/87ebcf7d-dafc-48b1-ac5d-a797761f94c7), where reviewers comment. Keep the Markdown and the doc in sync. The doc has a hand-made table of contents (TOC) under the byline whose links point at heading block ids; it is not in the Markdown, so add or fix its entries when headings change. The docx is no longer rebuilt: since 2026-10-17 the user wants revisions only in the Claude Doc. `docs/AoD_Task_Replay_Design_v1.0.docx` is stale and was never checked after the last build. `build_design_v10.py` renders that Markdown (headings, paragraphs, `- ` lists, pipe tables, fenced code, `![caption](file.png)` figures, inline bold/code/links) using v0.6's styles. It redraws `architecture.png` / `protocol.png` with Pillow, using the doc widgets' coordinates.
- The reviewer handout is a separate, condensed review edition. Since 1.4 it is its own Claude Doc (https://claude.ai/code/artifact/701c885a-bf4f-4c41-b197-c5c9070f13e1); the user exports it to Word for reviewers. `docs/AoD_Design_Review_v1.4.docx` is that Claude Docs export: it comes out on US Letter even when A4 is requested, and renders to 6 pages. `review-source/s00.md` mirrors it; keep the two in sync. It must stay readable in about 20 minutes, figures included: 1.7 is ~2,960 non-space characters (~510 of them a short demo code block), four figures (widgets copied from the detailed design's figures 1–4, with figures 2 and 3 swapped) and one table. Drafts at ~9,600 and ~4,500 were both rejected as too long. Keep it plain and leave detail to the detailed design. Reviewer comments come back as Word comments in a docx exported from Google Docs (1.3's are in `docs/AoD_Design_Review_v1.3.docx`, comments by Wenjie Hu); extract them from `word/comments.xml`. `build_review.py` (a copy of `build_design_v10.py`; lead-in lines ending in a full-width colon keep with the next block) can still render the local docx, but the figure PNGs (fig1, fig2-sequence, fig3, fig4) must first be taken from the review Claude Doc's docx export: the 1.3 PNGs were removed because they show the old diagrams; `review-source/outline.json` is stale (1.3 sections). Render check: `docker run python:3.10-slim` + `apt-get install libreoffice-writer fonts-noto-cjk` + `soffice --convert-to pdf`, then `pdftoppm`.
- `build_design.py` holds the shared python-docx helpers (`p`, `h`, `bullets`, `code`, `table`, `figure`, `link`), draws `architecture.png` / `protocol.png` with Pillow, then `exec`s `v06_body.py`. Edit document **content** in `v06_body.py`.
- `layer_v05.py` and `simplify_v04.py` are one-off migration scripts that rewrite `build_design.py` **in place** with asserted string replacements. Don't rerun them. `build_design_v05.py` is the frozen v0.5 builder.
- Each release was visually reviewed page by page (`v06-reviewed-pages.json` holds per-page PNG hashes; `v06-qa.json` holds counts and the publication record). If you change the doc, re-render it and re-inspect the changed pages.

### Design reader site

- `build_reader.py` parses `word/document.xml` straight from the docx with `zipfile` and ElementTree, without python-docx. It fills the `reader.html` template and copies `reader.css`, `reader.js`, the images and the source docx into `dist/`. `SOURCE` is hard-coded to the v0.6 docx in `source/`. To publish a new version, copy the new docx into `source/` and update `SOURCE`.
- `README.md` there is stale (it still describes v0.3 with 18 tables). Trust `content-verification.json` and the `SOURCE` constant instead.
- `.openai/hosting.json` deploys `dist/` as a **public** site (URL in `.aod-review/document/v06-qa.json`). Treat redeploying as outward-facing and ask first.
