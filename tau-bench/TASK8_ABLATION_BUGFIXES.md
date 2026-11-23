# Bugfix tracker: the ablation of Dory's optimizations on task 8

Bugs found while implementing the ablation (the plan: the Claude Doc "Dory Optimizations and Ablation Design", tab "Implementation: plan and effort"). Newest first; one section per bug.

| ID | Date | Introduced in | Found in | Fixed in | Where | Summary | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B10 | 2026-11-23 | not known (early validation, C3) | step 13 (the sweep) | not yet | early checks and the booking step outside V, ReAct at a = 2 | ReAct C3 at a = 2 ran 86% slower than C2, its bookings outside V failing with 40001 | open: one run; not known to be a bug |
| B9 | 2026-11-23 | step 12 (the `--max-calls` cap, not yet committed) | step 12 | step 12, before its commit | `task8_ablation_compare.MAX_CALLS_PER_TASK`, `capped` | the cap's bound of 100 calls per task is too low for step 13's base lines | fixed: the bound is the deadline over the shortest call |
| B8 | 2026-11-23 | before the ablation (the history family's `confirm_booking` prompt, used unchanged) | step 12 | not yet | `confirm_booking`'s answer | gpt-4o charged a certificate's whole amount, not the total, once | open: 1 in 890 `confirm_booking` calls; kept as an outcome unless it recurs |
| B7 | 2026-11-23 | step 6 (e9a5ca9; narrowed in step 8, 615f547) | step 12 | step 12, before its commit (not verified) | `task8_ablation.flight_rule`, `check_start` | gpt-4o still took HAT139 for the flight to book, in 7 of 890 `confirm_booking` calls | fix made; a replay did not reproduce the bug, so step 13's stop on agent errors is the check; the model check books 16 of 16 with it |
| B6 | 2026-11-22 | step 9 (99154f3, the test) | step 9 | not yet | `tests/test_task8_ablation.py::test_a_small_stage_on_the_fake_model` | the small-stage test failed once, cause unknown | open: not reproduced in 13 runs; its assertions now report what they saw |
| B5 | 2026-11-22 | step 9 | step 9 | step 9, before its commit (99154f3) | `task8_ablation.run_on_dbos`, `Timeline` | every request's exposure window was empty | fixed |
| B4 | 2026-11-22 | step 9 | step 9 | step 9, before its commit (99154f3) | `task8_ablation_compare.run` | resume could skip the workflow agent's runs | fixed |
| B3 | 2026-11-22 | step 6 (e9a5ca9) | step 8 | step 8 (615f547) | `task8_ablation.flight_rule`, `check_start` | gpt-4o read another flight's seats with the raw search far back | fixed; the model check then booked 48 of 48 |
| B2 | 2026-11-22 | step 6 | step 6 | step 6, before its commit (e9a5ca9) | `task8_ablation.injection` | the injected write could happen twice | fixed |
| B1 | 2026-11-22 | step 6 | step 6 | step 6, before its commit (e9a5ca9) | `task8_ablation.commit_write` | the injected write always failed | fixed |

Introduced in: the step whose code had the bug (with its commit when the bug was committed). Found in and fixed in: the step during which it was found and fixed; "before its commit" means the bug never reached the repository.

B1 and B2 are in the injection seam: the piece that commits one outside write, a fare change or a two-seat hold, at a chosen point in a request (`TASK8_ABLATION_INJECT`). The mechanism tests use it.

## B10: ReAct C3 at a = 2 was slower than C2 (open)

- **Steps:** introduced in: not known (the early validation that C3 adds); found in step 13 (the sweep, seed 0); not fixed.
- **Symptom:** in the sweep, ReAct C3 at a = 2 averaged 37.9 s a task against C2's 20.4 s, with the same LLM calls (12.2 and 12.1 a task) and every task booked. Its slowest tasks took 70 to 75 s: their `book_reservation` steps took 6 to 11 s (C2: 0.03 s), with 5 to 7 serialization failures (40001) and up to one lock timeout (55P03) outside V each, and 6 to 8 repairs. Over the run: 2.16 40001s a task against 0.06 for C2. No other C3 point shows it: ReAct C3 at a = 4, 6, 8 had 0.09 to 0.22 a task and was faster than C2, and the workflow agent's C3 at a = 2 had 0.19.
- **Cause:** not known. A guess, not checked: at a = 2 the search comes right before the booking, and the requests reach it at about the same time; C3's early checks re-read the hot row in SERIALIZABLE transactions while other requests' booking steps outside V write it, so SSI fails the bookings, and the attempt's waits after each failure (0.2 s doubling to 4 s) add up. One run on one seed; it may not recur.
- **What was done:** nothing yet. The point stays in the sweep as measured.
- **Status:** open.

## B9: the cap's bound of 100 calls per task is too low

- **Steps:** introduced in step 12 (the runner's `--max-calls` cap, written for the pilot and not committed yet); found in step 12 (while estimating step 13 by deadline); fixed in step 12, before its commit.
- **Symptom:** before each run, `capped` stops the runner if the calls made so far plus the run's bound could pass the cap. The bound is 32 tasks x `MAX_CALLS_PER_TASK` = 3,200 calls. The pilot already had a task with 98 calls (ReAct C2, a = 8). The design's event model gives step 13's base lines (C0, and ReAct C1) at a = 8 about 590 calls per task with the 5,400 s deadline, and still about 160 with a 300 s one. So one base-line run can make about 19,000 calls, six times the bound, and pass the cap by that much.
- **Cause:** the bound came from the hybrid series, whose 100 s deadline kept every task under 71 calls. The ablation's deadline is 54 times as long.
- **Fix:** the bound comes from the deadline: a task makes its calls one after another, each taking at least `SHORTEST_CALL_SECONDS` (0.43 s, the pilot's shortest of 6,761 gpt-4o calls was 0.429 s), so it can make at most ceil(deadline / 0.43) calls: 698 at the deadline step 13 now uses (300 s, the user's choice), and 22,336 per run of 32 tasks. `MAX_CALLS_PER_TASK` is gone; `capped` takes the deadline.
- **Found by:** the event model's calls per task at each deadline, against the pilot's 98.
- **Verified:** `test_the_cap_on_calls` (698 at 300 s, 233 at 100 s; the run that fits exactly and the one a call over; a shorter deadline, a smaller bound) and the small-stage test on the fake model (a resumed run stops one call short of its 2 x 698).

## B8: gpt-4o charged a certificate's whole amount once (open)

- **Steps:** introduced before the ablation (the history family's `confirm_booking` prompt, which the ablation uses unchanged); found in step 12 (the pilot); not fixed.
- **Symptom:** in the pilot's ReAct C2 run on seed 0, request_0015's first `confirm_booking` booked the right flight and both passengers, but paid `{"amount": 500.0, "payment_id": "certificate_0015"}`: the certificate's amount, not the total (2 x 174 = 348). The request ended as agent_error before it booked. No contention was involved: it was the request's first run, with no repair.
- **Cause:** a model error; the prompt says "Charge exactly the total". The answer's `check` (where the model works the total out) is dropped when the answer is parsed, so whether its total was right is not known.
- **What was done:** nothing yet. Once in the pilot's 890 `confirm_booking` calls; 2(c) saw one disagreement in 16,883 calls. Left as an outcome, as the design says, unless it recurs.
- **Status:** open.

## B7: gpt-4o still took HAT139 for the flight to book (fix made, not verified)

- **Steps:** introduced in step 6 (the install layer's flight rule, which has `confirm_booking` find the flight from the reservations and pick it from the search's three flights; e9a5ca9); narrowed in step 8 (B3's fix, 615f547); found in step 12 (the pilot); fixed in step 12, before its commit, but not verified.
- **Symptom:** in the pilot's 192 tasks (6 runs at a = 8, 890 `confirm_booking` calls), 7 ended as agent_error because `confirm_booking` declined: "not enough free economy seats for two passengers on flight HAT139" (6 times), or "not enough economy seats available for two passengers" (workflow C1, raw search). The flight to book is HAT271, which had seats every time (both of its seat flags true, fares 165 to 174). Per `confirm_booking` call: ReAct 6 of 595 (1.0%), workflow 1 of 295 (0.3%). Five of the seven were the request's first `confirm_booking`, so contention is not needed. The same request fails again: seed 1's request_0002 failed in C2 and in C3 at the same fare, and customer 23 failed on both seeds. Per task this is 3.6% (7 of 192), about 20 times what the design assumed from 2(c) (1 disagreement in 16,883 calls, about 11 expected in the set).
- **Cause:** not yet known. The reason names HAT139, so the model took HAT139 as the flight to book, not only HAT139's seats for HAT271's. HAT139 is listed first in the search and has 1 economy seat. Every customer also has an earlier ORD to PHL trip on HAT139 among the reservations opened. The failing customers had that trip 7 or 14 days before the target trip, never 21 days before. That is 7 of 7, against 22 of 32 customers with such a trip, so the evidence is weak. Two readings fit: gpt-4o took an older trip for the most recent one, or it took the first flight listed. The answer's `check`, which would show the flight the model wrote, is dropped when the answer is parsed, so it is not recorded.
- **Fix:** two changes in the install layer. (1) `confirm_booking`'s flight rule no longer has the model choose the trip again from the reservations: the trip is the reservation the last review names as `candidate_reservation_id` (every review already works it out, and its answer must agree with the scripted one), and the `check` begins with that reservation ID, then its first flight number, then that flight's seats. In every request the target trip is `past_1` and the one reservation opened after the last review (`past_7`) is on another route, so the last review's candidate is the trip the scripted answer books (`test_the_last_review_names_the_trip_the_scripted_answer_books`, and through the body on the database). Both prompt digests change, so step 13's runs and the model check are made with the new prompts. (2) An agent error's detail now ends with the text the model wrote (`; the model wrote '...'`, up to 4,000 characters), so the dropped `check` shows which flight it read. The mechanism tests' committed results keep the old digests.
- **Found by:** the pilot's agent errors.
- **Verified:** not yet. A replay (the user's cheaper check, 42 gpt-4o calls, about $0.42): the 7 distinct failing inputs (B7's 6 and B8's), rebuilt from the run records (scripted answers up to `confirm_booking`, the search's HAT271 entry set to the recorded fare and seats), each sent 3 times with the old prompt and 3 with the new. All 42 answers agreed: the old prompt booked HAT271 in 21 of 21 and paid the total, so the replay did not reproduce the bug and cannot show the fix works. With the new prompt the check began with the right reservation (`history_00NN`) in 21 of 21. So the errors are rare answers at temperature 0, not answers fixed by the input (or the input on Dory differs from the rebuilt one in a way not found). A test of the fix's effect needs a volume of calls like the pilot's. Step 13's stop on agent errors is that test: at the pilot's rate (8 in 6,761 calls) it stops the stage after about 3,000 to 4,000 calls. Then the model check with the new prompts, at a = 2 and 8 only (the user's choice: a = 8 is where the errors were and the search is furthest back, a = 2 the other end), both searches, both agents, 2 requests each: 16 of 16 booked, 160 calls, no retry (`results/task8-ablation-model-check/model_check_gpt-4o.json`; step 8's two checks with the old prompts are in `superseded/`). The mechanism tests were not run again; their committed results keep the old prompt digests.
- **Status:** fix made, not verified.

## B6: the small-stage test failed once (open)

- **Steps:** introduced in step 9 (the test, written in that step and committed as 99154f3); found in step 9; not fixed yet.
- **Symptom:** in one run of the ablation, history, b_oltp and compare suites together (155 tests), `test_a_small_stage_on_the_fake_model` failed on an assertion without a message; the other 154 passed.
- **Cause:** unknown. That run's output was not kept, and pytest's one-line summary showed only that an assertion with no message failed.
- **What was done:** the test then passed 12 times alone and once in a run of the whole ablation file. Its assertions without a message (request outcomes and windows, the runs after resume, the refused resume, the pairs) now carry messages that show the outcome, the problems or the output, so a repeat shows the cause.
- **Status:** open.

## B5: every request's exposure window was empty

- **Steps:** introduced in step 9 (the timeline added to the install layer for the runner); found and fixed in step 9, before its commit (99154f3).
- **Symptom:** in the runner's first fake-model run, every request's window was missing, so the window columns of the summary were empty.
- **Cause:** the install layer put its timeline handler on Dory's logger before the method's own launch hook ran, and that hook (task 8's event counter, `count_dory_events`) sets every handler already on the logger to `DORY_LOG_LEVEL`, INFO by default. The timeline then never saw Dory's DEBUG events.
- **Fix:** the timeline goes on the logger after the method's launch hook, at DEBUG.
- **Found by:** the runner's smoke run on the fake model; a one-task probe through the launcher showed the handler attached but holding no events.
- **Verified:** the probe again (the early-validation case: search, early miss, early repair, search, commit) and the smoke run: every booked request has a window, and the windows with fare changes are the ones where the fare came back.

## B4: resume could skip the workflow agent's runs

- **Steps:** introduced in step 9 (the runner); found and fixed in step 9, before its commit (99154f3).
- **Symptom:** a test that every run of every stage has a key of its own failed: the sweep's 30 runs had 16 keys.
- **Cause:** a key names the condition and the cell (position, line, injected write) but not the agent, as task 8's keys leave out the method. Resume skipped a run whose key and seed it had kept, so after a ReAct run it would have skipped the workflow run with the same key and seed.
- **Fix:** resume matches on agent, key and seed; config.json's run order names the agent too. The keys stay as the design names them.
- **Found by:** the runner's tests without a database.
- **Verified:** the test (unique per agent, key and seed), and the fake-model test's resume: the kept runs stay as they were and only the new seed's pair runs.

## B3: gpt-4o read another flight's seats with the raw search far back

- **Steps:** introduced in step 6 (the install layer's prompts, committed as e9a5ca9; step 7's scripted tests could not catch it, the scripted model reads no prompt); found in step 8 (the first gpt-4o run); fixed in step 8 (615f547).
- **Symptom:** in the gpt-4o model check, every configuration booked except the raw search at a = 8 (the search first, eight calls before `confirm_booking`): there `confirm_booking` declined, "not enough economy seats for two passengers on HAT271", in 2 of 4 requests, then in 7 of 8 when measured again. HAT271 has 400.
- **Cause:** the search lists three ORD to PHL flights; HAT139, listed before HAT271, has 1 economy seat. The ablation's flight rule named the chosen flight's fare (`prices.economy`) but no longer its seats field, as task 8's own prompt does. gpt-4o took the right fare and the wrong flight's seats. The predicate search, whose description names `seat_flags`, booked every time.
- **Fix:** two changes to `confirm_booking`'s prompt, the same for both variants except for the field names. The flight rule names that flight's seats (`available_seats.economy`, or `seat_flags.economy.for_1` and `for_2` with the predicate search) and says to read them from that flight only. The `check` object the model fills in before it decides now starts with the flight number and its seats. The check is dropped when the answer is parsed, so nothing downstream changes; both prompt digests change.
- **Found by:** step 8's model check; a probe of `confirm_booking` alone showed the model's `check` with the right fare.
- **Verified:** six probes at a = 8 with the raw search, both agents: every one wrote `"flight": "HAT271", "seats": 400` and booked. Then the model check: 32 of 32 requests booked (a = 2, 4, 6, 8; both searches; both agents; 2 requests each), and 16 of 16 more at a = 8 (4 requests each).

## B2: the injected write could happen twice

- **Steps:** introduced in step 6 (the injection seam); found and fixed in step 6, before its commit (e9a5ca9).
- **Symptom:** in an end-to-end run with two requests on the same flight date, the fare moved twice, 174 to 191 to 209, though the seam should write once.
- **Cause:** the hook checked whether anyone had written yet, and recorded the write only after it finished. Both requests reached the injection point at the same moment, both saw that nobody had, and both wrote.
- **Fix:** a lock around the check. The first request to arrive claims the write in the same step it checks, so a second one sees it taken and does nothing.
- **Found by:** the end-to-end run through the launcher (2 workers, both requests on the hot date).
- **Verified:** the run again: one write recorded, both requests booked, the business and consistency checks pass.
- **Note:** the planned mechanism tests run one request alone, where this cannot happen; the fix makes the seam correct whatever the workers.

## B1: the injected write always failed

- **Steps:** introduced in step 6 (the injection seam); found and fixed in step 6, before its commit (e9a5ca9).
- **Symptom:** every request in a run with an injection failed with `DoryError: WORKFLOW_ERROR`; the same run without the injection booked.
- **Cause:** the write first read the flight's ladder prices, then wrote, on the same database connection. The read silently opened a transaction on that connection (SQLAlchemy's autobegin), and the write's own `begin()` was refused: "This connection has already initialized a SQLAlchemy Transaction() object".
- **Fix:** end the read's transaction with a rollback right after the prices are read, so the write begins on a clean connection.
- **Found by:** the end-to-end run through the launcher; calling `commit_write` directly showed the error.
- **Verified:** the end-to-end runs with a fare change and with a seat hold injected: every request booked, the checks pass.
