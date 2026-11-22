# Bugfix tracker: the ablation of Dory's optimizations on task 8

Bugs found while implementing the ablation (the plan: the Claude Doc "Dory Optimizations and Ablation Design", tab "Implementation: plan and effort"). Newest first; one section per bug.

| ID | Date | Step | Where | Summary | Status |
| --- | --- | --- | --- | --- | --- |
| B2 | 2026-11-22 | 6, install layer | `task8_ablation.injection` | the injected write could happen twice | fixed before step 6 was committed |
| B1 | 2026-11-22 | 6, install layer | `task8_ablation.commit_write` | the injected write always failed | fixed before step 6 was committed |

Both are in the injection seam: the piece that commits one outside write, a fare change or a two-seat hold, at a chosen point in a request (`TASK8_ABLATION_INJECT`). The mechanism tests use it.

## B2: the injected write could happen twice

- **Symptom:** in an end-to-end run with two requests on the same flight date, the fare moved twice, 174 to 191 to 209, though the seam should write once.
- **Cause:** the hook checked whether anyone had written yet, and recorded the write only after it finished. Both requests reached the injection point at the same moment, both saw that nobody had, and both wrote.
- **Fix:** a lock around the check. The first request to arrive claims the write in the same step it checks, so a second one sees it taken and does nothing.
- **Found by:** the end-to-end run through the launcher (2 workers, both requests on the hot date).
- **Verified:** the run again: one write recorded, both requests booked, the business and consistency checks pass.
- **Note:** the planned mechanism tests run one request alone, where this cannot happen; the fix makes the seam correct whatever the workers.

## B1: the injected write always failed

- **Symptom:** every request in a run with an injection failed with `DoryError: WORKFLOW_ERROR`; the same run without the injection booked.
- **Cause:** the write first read the flight's ladder prices, then wrote, on the same database connection. The read silently opened a transaction on that connection (SQLAlchemy's autobegin), and the write's own `begin()` was refused: "This connection has already initialized a SQLAlchemy Transaction() object".
- **Fix:** end the read's transaction with a rollback right after the prices are read, so the write begins on a clean connection.
- **Found by:** the end-to-end run through the launcher; calling `commit_write` directly showed the error.
- **Verified:** the end-to-end runs with a fare change and with a seat hold injected: every request booked, the checks pass.
