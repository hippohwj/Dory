# Bugfix tracker: the ablation of Dory's optimizations on task 8

Bugs found while implementing the ablation (the plan: the Claude Doc "Dory Optimizations and Ablation Design", tab "Implementation: plan and effort"). Newest first; one section per bug.

| ID | Date | Introduced in | Found in | Fixed in | Where | Summary | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B6 | 2026-11-22 | step 9 (99154f3, the test) | step 9 | not yet | `tests/test_task8_ablation.py::test_a_small_stage_on_the_fake_model` | the small-stage test failed once, cause unknown | open: not reproduced in 13 runs; its assertions now report what they saw |
| B5 | 2026-11-22 | step 9 | step 9 | step 9, before its commit (99154f3) | `task8_ablation.run_on_dbos`, `Timeline` | every request's exposure window was empty | fixed |
| B4 | 2026-11-22 | step 9 | step 9 | step 9, before its commit (99154f3) | `task8_ablation_compare.run` | resume could skip the workflow agent's runs | fixed |
| B3 | 2026-11-22 | step 6 (e9a5ca9) | step 8 | step 8 (615f547) | `task8_ablation.flight_rule`, `check_start` | gpt-4o read another flight's seats with the raw search far back | fixed; the model check then booked 48 of 48 |
| B2 | 2026-11-22 | step 6 | step 6 | step 6, before its commit (e9a5ca9) | `task8_ablation.injection` | the injected write could happen twice | fixed |
| B1 | 2026-11-22 | step 6 | step 6 | step 6, before its commit (e9a5ca9) | `task8_ablation.commit_write` | the injected write always failed | fixed |

Introduced in: the step whose code had the bug (with its commit when the bug was committed). Found in and fixed in: the step during which it was found and fixed; "before its commit" means the bug never reached the repository.

B1 and B2 are in the injection seam: the piece that commits one outside write, a fare change or a two-seat hold, at a chosen point in a request (`TASK8_ABLATION_INJECT`). The mechanism tests use it.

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
