# Bugfix tracker: the ablation of Dory's optimizations on task 8

Bugs found while implementing the ablation (the plan: the Claude Doc "Dory Optimizations and Ablation Design", tab "Implementation: plan and effort"). Newest first; one section per bug.

| ID | Date | Step | Where | Summary | Status |
| --- | --- | --- | --- | --- | --- |
| B3 | 2026-11-22 | 8, model check | `task8_ablation.flight_rule`, `check_start` | gpt-4o read another flight's seats with the raw search far back | fixed; the model check then booked 48 of 48 |
| B2 | 2026-11-22 | 6, install layer | `task8_ablation.injection` | the injected write could happen twice | fixed before step 6 was committed |
| B1 | 2026-11-22 | 6, install layer | `task8_ablation.commit_write` | the injected write always failed | fixed before step 6 was committed |

B1 and B2 are in the injection seam: the piece that commits one outside write, a fare change or a two-seat hold, at a chosen point in a request (`TASK8_ABLATION_INJECT`). The mechanism tests use it.

## B3: gpt-4o read another flight's seats with the raw search far back

- **Symptom:** in the gpt-4o model check, every configuration booked except the raw search at a = 8 (the search first, eight calls before `confirm_booking`): there `confirm_booking` declined, "not enough economy seats for two passengers on HAT271", in 2 of 4 requests, then in 7 of 8 when measured again. HAT271 has 400.
- **Cause:** the search lists three ORD to PHL flights; HAT139, listed before HAT271, has 1 economy seat. The ablation's flight rule named the chosen flight's fare (`prices.economy`) but no longer its seats field, as task 8's own prompt does. gpt-4o took the right fare and the wrong flight's seats. The predicate search, whose description names `seat_flags`, booked every time.
- **Fix:** two changes to `confirm_booking`'s prompt, the same for both variants except for the field names. The flight rule names that flight's seats (`available_seats.economy`, or `seat_flags.economy.for_1` and `for_2` with the predicate search) and says to read them from that flight only. The `check` object the model fills in before it decides now starts with the flight number and its seats. The check is dropped when the answer is parsed, so nothing downstream changes; both prompt digests change.
- **Found by:** step 8's model check; a probe of `confirm_booking` alone showed the model's `check` with the right fare.
- **Verified:** six probes at a = 8 with the raw search, both agents: every one wrote `"flight": "HAT271", "seats": 400` and booked. Then the model check: 32 of 32 requests booked (a = 2, 4, 6, 8; both searches; both agents; 2 requests each), and 16 of 16 more at a = 8 (4 requests each).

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
