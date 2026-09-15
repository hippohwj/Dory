# Tree-shape statistics under best-of-N

Characterization of the candidate-fanout tree that CRMArena-Pro produce
if extended with **self-consistency / best-of-N (N trials per task instance,
execution-aware selector at the end)** — and how that tree shape compares
against existing measurements on BIRD-Dev × DeepEye-SQL (read-side best-of-N
SQL) and on two software-dev PR exploration datasets (`commonwealth`,
`superset`).

The companion analysis on BIRD-Dev lives at
`~/AoDDemo/BranchedUpdate/db-fork/speculative_planning/best-of-N/bird/README.md`;
this document uses the same parameter set (D, F_r, F_i, γ_argmax, branch
lifetime) so the workloads are directly comparable.

---

## How CRMArena maps onto best-of-N

Under "self-consistency with N trials" or "best-of-N with execution-aware
selector," each task instance becomes a tree like:

```
                     task instance (e.g. handle_time #880)
                                │
        ┌─────────┬─────────┬───┴───┬─────────┬─────────┐
        ▼         ▼         ▼       ▼         ▼         ▼      (N parallel branches)
   trajectory  traj.    traj.    traj.    traj.    traj.       F_r = N (say 12)
        │
   <think><exec SOQL_1><obs>                                    each trajectory is a
   <think><exec SOQL_2><obs>                                    linear ReAct chain
   <think><exec SOQL_3><obs>                                    of agent turns
   <think><respond answer>                                      (length = D within branch)
        │
   ────►  execution-aware selector (consensus + result validity) ◄─── selector
        │
   chosen answer
```

A **branch** here = one full agent trajectory (multiple SOQL reads on its own
DB branch, then a respond). The selector compares the N final answers (or
trajectories) and picks one. N−1 branches discarded by design — same loss-rate
semantics as DeepEye-SQL.

Three differences from BIRD-Dev × DeepEye-SQL are worth pinning down up front:

- **Reads, not a single SQL.** Each branch issues *multiple* read queries over
  its lifetime (3–10 SOQL turns is typical for `handle_time`-class tasks), not
  one SQL execute.
- **Branch lives for the whole agent trajectory.** Best-of-N's branch lifetime
  in BIRD is dominated by SQL execute (~10 ms); CRMArena's branch lives across
  LLM thinking time too (~30–90 s walltime on `gpt-4o-mini`).
- **No revision chain.** DeepEye-SQL's `F_i = 1` came from a deterministic
  revision step. CRMArena's per-branch structure is a ReAct loop with no
  fan-out (unless you also add per-turn SOQL candidate sampling — see
  "Variant B" below).

---

## Derivation of each parameter

Using N = 12 trials, `max_turns = 20`, and the agent trajectory characteristics
observed in the smoke run (gpt-4o-mini, B2B Org, `handle_time` task):

| Param | Value | Reasoning |
|---|---|---|
| **D** (depth) | **p50 = 3–4 turns, p95 = 8, max = 20** | Median ReAct chain length per trajectory. Simple tasks (e.g. `handle_time` successes) resolve in 2–4 turns; harder DATABASE tasks (`monthly_trend_analysis`, `conversion_rate_comprehension`) take 5–10. The 20 cap is `--max_turns`. |
| **F_r** (root fanout) | **N = 12** (parameter) | One root → N parallel trial trajectories. N is the self-consistency knob — 5, 10, 12, and 20 are common. |
| **F_i** (intermediate fanout) | **1** (linear ReAct chain) | No fan-out inside a single trajectory: the agent picks exactly one action per turn. Same signature as DeepEye-SQL's revision chain. (Becomes higher only if you also add per-turn SOQL candidate sampling — see Variant B.) |
| **γ_argmax** (loss rate) | **0.917** (= 1 − 1/N for N=12) | Pure argmax / majority-vote selection discards N−1 of N. Matches DeepEye-SQL exactly at N=12. |
| **Branch lifetime p50** | **~30 s** (full traj.) or **~0.5 s** (DB-active only) | Two distinct numbers depending on the branching model. Walltime per trajectory: ~30 s median on gpt-4o-mini (LLM latency dominates). DB-active time only: ~3–4 turns × ~150 ms SOQL = ~0.5 s. |
| **Branch lifetime p95** | **~90 s** (full) or **~1.5 s** (DB-active) | Longer trajectories: 8–10 turns. |

---

## Comparison table (extends BIRD-Dev × DeepEye-SQL README)

| Parameter | **CRMArena × best-of-N** (proposed) | **BIRD-Dev × DeepEye-SQL** | **commonwealth** (PRs) | **superset** (PRs) | BranchBench Table 3 |
|---|---|---|---|---|---|
| Sample size | **100 q × N=12 = 1,200 branches** (proposed) | 5 q / 60 branches | 17 windows / 1,515 PRs | 133 windows / 3,348 PRs | — |
| **D** | **p50=3–4, p95=8, max=20** | 2 | p50=1, max=3 | p50=1, max=2 | 4 |
| **F_r** | **12** (N, parameter) | 12 | p50=10 | p50=16 | 4 |
| **F_i** | **1** (no per-turn sampling) | 1 | p50=0, max=135 | p50=0, max=1 | 1 |
| **γ_argmax** | **0.917** (= 1 − 1/N) | 0.917 | p50=0.14 | p50=0.17 | — |
| **Branch lifetime p50** | **~30 s** (full traj.) / ~0.5 s (DB-active) | ~9.5 ms (SQL only) | 23.7 hours | 0.8 hours | — |
| **Branch lifetime p95** | **~90 s** (full traj.) / ~1.5 s (DB-active) | ~19.3 ms (SQL only) | 1,256 hours (~52 d) | 72.2 hours (~3 d) | — |

### A note on how D is counted

D follows the BIRD-Dev convention of **procedural-pipeline depth** — each
sequential step in the pipeline counts as one depth level, even if its
fan-out is 1. BIRD-Dev × DeepEye-SQL has D=2 because there are two sequential
steps (candidate generation, then revision), not because the *tree* branches
twice — the revision step has F_i=1 (one revision per candidate, no
branching) but still adds a depth level.

By the same convention, CRMArena's ReAct loop adds one depth level per agent
turn. The chain is linear (F_i=1, no per-turn branching), so structurally
the tree forks only once at the root (F_r=12) — but the procedural depth
along any single trajectory's path is N_turns = 3–8. If you prefer strict
*tree-fanout depth* (only counting levels where F_i > 1 or F_r > 1),
single-level CRMArena collapses to D=1 and DeepEye-SQL collapses to D=1 as
well, breaking comparability with the published BranchBench numbers — so the
table uses the procedural-pipeline definition throughout.

---

## Cross-cutting observations

### 1. CRMArena fills the missing middle of the lifetime spectrum

- DeepEye-SQL: ~10 ms / branch.
- **CRMArena: ~0.5–90 s / branch** (depending on whether you count LLM thinking
  time inside the branch lifetime).
- PR-based: hours to days.

That's a span of **6–7 orders of magnitude**. CRMArena lands ~10⁴× longer than
DeepEye-SQL and ~10²–10³× shorter than PR workflows. The same branching
infrastructure now has to span 8 orders of magnitude in branch lifetime if it's
to serve all three. That's a meaningful design constraint for a branching DB.

### 2. Depth is the most divergent parameter

- DeepEye-SQL: D = 2 (one fan-out + one fixed revision step).
- PR-based: D = 1–3 (mostly forks off main, occasional stacking).
- **CRMArena: D = 3–8 typical, 20 hard cap.**

This is the structural consequence of multi-turn agents. Best-of-N on a
*one-shot* SQL workload has shallow trees; best-of-N on a *multi-step agent*
workload has dense trees. BranchBench's assumed D=4 fits CRMArena reasonably
well but understates BIRD and overstates PR.

### 3. F_r is consistent across all workload classes (10–20)

DeepEye-SQL's 12, PRs' 10–16, CRMArena's hypothetical 12 — there appears to be
a "natural" parallel-branch budget around 10–20 regardless of workload type.
This is the easiest parameter to align across workloads in a benchmark suite.

### 4. γ_argmax inverts again, but consistently within agentic workloads

- **Agentic (DeepEye-SQL, CRMArena): γ ≈ 0.92** (discards by design — selection
  IS the value-add).
- **Human (PRs): γ ≈ 0.15** (mostly merged — branches that exist usually ship).

CRMArena and DeepEye-SQL both burn 90 %+ of created branches as a *feature*,
not waste. A branching DB's GC and pricing model needs to assume this for the
agentic class.

### 5. F_i = 1 — but for a different reason than DeepEye-SQL

- DeepEye-SQL: F_i = 1 because each candidate gets exactly one deterministic
  revision.
- CRMArena: F_i = 1 because the ReAct loop is a linear chain (one action per
  turn).

Different mechanisms, identical signature. A branching DB built to handle
F_i = 1 should work for both — but only because neither system uses per-step
branching internally yet. See Variant B below.

---

## Variant B — if "execution-aware selector" also fans out per turn

If you read "execution-aware selector" as *per-turn* SOQL sampling (issue K
candidate queries each turn, run all K on branches, pick the one whose result
best matches consensus or schema expectations), the parameters shift
dramatically:

| Param | Single-level best-of-N | **Per-turn SOQL sampling** (K=3) |
|---|---|---|
| D | 3–8 | 3–8 |
| F_r | 12 | 1 (or 12 × 3 if combined with top-level best-of-N) |
| **F_i** | **1** | **3** (per-turn fan-out) |
| Total branches per task | 12 | **3^D ≈ 27 – 6,561** (depth-dependent) |
| γ_argmax | 0.917 | **~0.97 – 0.9999** (most paths discarded at every depth) |
| **Branch lifetime p50** | ~30 s (full traj.) / ~0.5 s (DB-active) | **~200 ms** (one SOQL execute + branch create/destroy) |
| **Branch lifetime p95** | ~90 s (full) / ~1.5 s (DB-active) | **~500 ms – 1 s** |

Per-turn SOQL-sampling branches are short-lived because each branch covers
only **one SOQL execution attempt**, not a whole trajectory. That puts
Variant B branches in roughly the same lifetime band as BIRD-Dev's
per-candidate SQL branches (~10 ms on SQLite, ~150–500 ms with Neon-style
branch create/destroy) — just slower because Salesforce REST API latency
dominates over SQLite's in-process query cost.

This pushes the tree structurally **denser than anything in the comparison
table**. F_i = 3, exponential in depth → the branching DB has to handle
thousands of short-lived branches per task instead of 12 longer-lived ones.
That's a fundamentally different load profile and would justify Neon-style
cheap branching even more strongly.

---

## What this implies for a branching-DB design

Three concrete pressures from the table:

- **Lifetime range needs to span 8 orders of magnitude** (10 ms BIRD → 10² days
  PR). Pricing and GC heuristics tuned for either end alone will misfire on the
  other. CRMArena fits the middle and is a useful stress test of the middle
  ground.
- **Read-only, multi-query branches** (CRMArena, BIRD) want fast `branch_create`
  + many cheap reads + fast `branch_destroy`. The branch never gets writes;
  CoW with no commit overhead is the right model.
- **D = 3–8 with possible Variant B explosion to F_i = 3** means the branching
  DB needs efficient **nested** branch operations (branch-of-branch creation),
  not just root-level fan-out. BIRD doesn't stress this dimension; CRMArena
  does, and Variant B stresses it severely.
