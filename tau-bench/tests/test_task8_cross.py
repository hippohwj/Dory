"""
Task 8 across the four methods (plain, long-ssi, dory, dory-facts), each
run as its own process through its command line, as the runner will run
them (DBOS is one instance per process):

- private inventory, 4 workers x 2 requests: every method ends with the
  same business tables;
- a small contended run, 4 workers x 2 requests, h = 1, d = 0.2 s: every
  request completes, the business check passes, the protected methods
  are consistent and plain is not;
- capacity, 3 seats and 4 two-passenger requests on group 0: exactly one
  booking per method, the other three declined for want of seats (the
  protected methods on a search that saw the 1 seat left).

Needs the database connect_db() uses (TAU2_POSTGRES_*), dory-dbos and
dory-core on PYTHONPATH (the method processes inherit it); uses its own
database, TASK8_DATABASE (tau2_task8_test). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-dbos:../dory-core \\
        python -m pytest -q tests/test_task8_cross.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from collections import Counter
from pathlib import Path

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import pytest

if not os.environ.get("TAU2_POSTGRES_HOST"):
    pytest.skip("needs TAU2_POSTGRES_HOST", allow_module_level=True)
pytest.importorskip("dbos._dory_adapter", reason="needs dory-dbos")
pytest.importorskip("dory")

from premise_bench import task8_common as t8

TAU_BENCH = Path(__file__).resolve().parents[1]

# method -> its module and command-line arguments
METHODS = {
    "plain": ("premise_bench.task8_isos", []),
    "long-ssi": ("premise_bench.task8_dbos_cc", []),
    "dory": ("premise_bench.task8_dory", ["--variant", "dory"]),
    "dory-facts": ("premise_bench.task8_dory", ["--variant", "dory-facts"]),
}
PROTECTED = ["long-ssi", "dory", "dory-facts"]


@pytest.fixture(scope="module", autouse=True)
def template():
    try:
        t8.odbc_config()
    except RuntimeError as e:
        pytest.skip(str(e))
    t8.build_template()


def run_method(
    method: str,
    manifest: dict,
    tmp_path: Path,
    reasoning_seconds: float,
    calls: int = 4,
) -> tuple[dict, dict[str, str]]:
    """One run of the manifest in a process of its own: its output and the business tables' hashes after it."""

    module, extra = METHODS[method]
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    out = tmp_path / f"{method}.json"
    run_id = f"test-{uuid.uuid4().hex[:8]}"
    env = {
        **os.environ,
        "TASK8_DATABASE": t8.TASK8_DATABASE,
        "TASK8_REASONING_SECONDS": str(reasoning_seconds),
        "TASK8_REASONING_CALLS": str(calls),
    }
    done = subprocess.run(
        [sys.executable, "-m", module, "--manifest", str(manifest_path),
         "--run-id", run_id, "--out", str(out), *extra],
        cwd=TAU_BENCH,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, f"{method} failed:\n{done.stdout}\n{done.stderr}"
    result = json.loads(out.read_text())
    assert result["run_id"] == run_id
    assert len(result["records"]) == len(manifest["requests"])
    return result, t8.table_hashes(t8.TASK8_DATABASE)


def outcomes(result: dict) -> Counter:
    return Counter(r["outcome"] for r in result["records"])


def test_private_inventory_ends_with_the_same_tables(tmp_path):
    manifest = t8.make_manifest(4, "private", seed=0, requests_per_worker=2)
    hashes = {}
    for method in METHODS:
        result, hashes[method] = run_method(method, manifest, tmp_path, 0.05)
        assert outcomes(result) == {"booked": 8}, (method, result["records"])
        assert result["business_check"] == [], method
        assert result["consistency_check"] == [], method

    assert t8.initial_seats(manifest) == t8.TARGET_SEATS
    first = hashes["plain"]
    assert "booking_audit" in first and "reservations" in first
    for method, tables in hashes.items():
        assert tables == first, (method, {t for t in tables if tables[t] != first.get(t)})


def test_a_contended_run(tmp_path):
    manifest = t8.make_manifest(4, "hotspot:1", seed=0, requests_per_worker=2)
    assert {r["target_group"] for r in manifest["requests"]} == {0}
    results = {}
    for method in METHODS:
        result, _ = run_method(method, manifest, tmp_path, 0.2)
        results[method] = result
        assert outcomes(result) == {"booked": 8}, (method, result["records"])
        assert set(result["workflows"].values()) == {"SUCCESS"}, method
        assert result["business_check"] == [], (method, result["business_check"])

    for method in PROTECTED:
        assert results[method]["consistency_check"] == [], method
    # plain's first four requests search 400 seats together, and three of
    # them book after another's booking: their searches are stale.
    assert len(results["plain"]["consistency_check"]) >= 1

    # The reruns each method pays (the conflict-validation expectations).
    for r in results["plain"]["records"]:
        assert r["reasoning"] == {stage: 1 for stage in t8.STAGES}
    for method in ["dory", "dory-facts"]:
        for r in results[method]["records"]:
            assert (r["reasoning"]["pick_history"], r["reasoning"]["search_params"]) == (1, 1)
    for r in results["dory-facts"]["records"]:
        assert r["reasoning"] == {stage: 1 for stage in t8.STAGES}
    assert any(r["tool_attempts"]["attempt"] > 1 for r in results["long-ssi"]["records"])


def test_capacity(tmp_path):
    """3 seats, 4 requests for two passengers each on group 0's date."""

    manifest = t8.make_manifest(4, "hotspot:1", seed=0, requests_per_worker=1, seats=3)
    date = t8.group_date(0)
    assert {r["date"] for r in manifest["requests"]} == {date}
    assert t8.initial_seats(manifest) == 3
    at_confirm = f"not enough seats on {t8.TARGET_FLIGHT} on {date}"  # confirm_booking declined
    at_booking = f"not enough seats on flight {t8.TARGET_FLIGHT}"     # book_reservation refused

    for method in METHODS:
        result, _ = run_method(method, manifest, tmp_path, 0.2)
        records = result["records"]
        assert outcomes(result) == {"booked": 1, "rejected": 3}, (method, records)
        assert result["business_check"] == [], (method, result["business_check"])
        booked = next(r for r in records if r["outcome"] == "booked")
        assert booked["search_seats"] == 3 and len(booked["booking"]["passengers"]) == 2
        for r in records:
            if r["outcome"] != "rejected":
                continue
            assert r["detail"] in (at_confirm, at_booking), (method, r["detail"])
            assert r["reply"], method
            if method in PROTECTED:
                # The decision was made on the inventory left after the booking.
                assert (r["detail"], r["search_seats"]) == (at_confirm, 1), (method, r)
        if method in PROTECTED:
            assert result["consistency_check"] == [], method


def test_three_call_variant(tmp_path):
    """TASK8_REASONING_CALLS=3, each method in its own process: on private
    inventory every method ends with the business tables of a four-call run
    and makes no final_response call; with 3 seats on group 0 each method
    books once and declines three, each declined request still replying."""

    manifest = t8.make_manifest(4, "private", seed=0, requests_per_worker=2)
    four, expected = run_method("plain", manifest, tmp_path, 0.05)
    assert "reasoning_calls" not in four
    for method in METHODS:
        result, tables = run_method(method, manifest, tmp_path, 0.05, calls=3)
        assert result["reasoning_calls"] == 3, method
        assert outcomes(result) == {"booked": 8}, (method, result["records"])
        assert tables == expected, (method, {t for t in tables if tables[t] != expected.get(t)})
        for r in result["records"]:
            assert r["reasoning"]["final_response"] == 0, method
            assert r["reply"].startswith("Your one-way economy reservation"), method

    capacity = t8.make_manifest(4, "hotspot:1", seed=0, requests_per_worker=1, seats=3)
    for method in METHODS:
        result, _ = run_method(method, capacity, tmp_path, 0.2, calls=3)
        records = result["records"]
        assert outcomes(result) == {"booked": 1, "rejected": 3}, (method, records)
        assert result["business_check"] == [], (method, result["business_check"])
        for r in records:
            assert r["reasoning"]["final_response"] == 0, method
            if r["outcome"] == "rejected":
                assert r["reply"].startswith("Sorry, I could not book this trip"), (method, r["reply"])
        if method in PROTECTED:
            assert result["consistency_check"] == [], method
