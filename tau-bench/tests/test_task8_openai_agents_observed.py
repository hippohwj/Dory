"""
dory-c2a and dory-c2 without a database: the search calls the fake model
makes, run through toolspec's declaration of the search's result (the
same code @observed runs in the tools), and the decisions taken from what
they read.

- c2a's search reads exactly task8_common.search_facts;
- c2's three conditions decide as task8_common.decide does, for fares and
  seat counts on either side of each threshold, and the charge written as
  an expression on the fare's handle comes to decide's total; a fare that
  no certificate covers, which decide refuses, c2 books and the booking
  tool refuses;
- c2's reply names the charge as {{...}}, which the handles fill in;
- the booking's call reads only whether it booked.

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_openai_agents_observed.py
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("agents", reason="needs openai-agents")
pytest.importorskip("dory_openai_agents", reason="needs dory-openai-agents")

import toolspec

from premise_bench import task8_common as t8
from premise_bench import task8_openai_agents as agents
from premise_bench import task8_tools

FLIGHT = t8.TARGET_FLIGHT


def seen_before_the_search() -> dict:
    """What the model has read when it searches: the request, the profile
    as get_user_details returns it, and the search's parameters."""

    req = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)["requests"][0]
    person = t8.customer(1)
    user = {
        "user_id": req["customer_id"],
        "name": {"first_name": person["first_name"], "last_name": person["last_name"]},
        "dob": person["dob"],
        "payment_methods": {
            req["certificate_id"]: {"source": "certificate", "id": req["certificate_id"],
                                    "amount": t8.CERTIFICATE_AMOUNT},
            req["credit_card_id"]: {"source": "credit_card", "id": req["credit_card_id"]},
        },
        "saved_passengers": [],
        "reservations": [req["historical_reservation_id"]],
    }
    params = {"origin": t8.ORIGIN, "destination": t8.DESTINATION, "date": req["date"], "flight_number": FLIGHT}
    return {"request": req["request_text"], "user": user, "params": params}


def flights(price: int, seats: int) -> list[dict]:
    """A search's result: the target flight and another one on the route."""

    return [
        {"flight_number": FLIGHT, "origin": t8.ORIGIN, "destination": t8.DESTINATION, "status": "available",
         "prices": {"economy": price, "business": 900}, "available_seats": {"economy": seats, "business": 10}},
        {"flight_number": "HAT999", "origin": t8.ORIGIN, "destination": t8.DESTINATION, "status": "available",
         "prices": {"economy": 99, "business": 900}, "available_seats": {"economy": 50, "business": 10}},
    ]


def searched(call: dict, found: list[dict], step) -> list[dict]:
    """The search's call as the model made it, run on found as the search
    tool runs: asked for one flight number, it returns only that flight."""

    declared = toolspec.Observed("search_direct_flight", task8_tools.SEARCH_RETURNS, read_only=True)
    arguments = {key: call[key] for key in ("origin", "destination", "date", "flight_number")}

    def search(origin, destination, date, flight_number):
        return json.dumps([row for row in found if flight_number in (None, row["flight_number"])])

    return json.loads(declared.run(
        search, arguments, observe=call.get("observe"), bind=call.get("bind"), env=step, text=True,
    ))


PRICES = (150, 174, 235, 249, 250, 251, 400, 500, 501)
SEATS = (0, 1, 2, 3)


@pytest.mark.parametrize("price", PRICES)
def test_c2a_reads_what_decide_decides_on(price):
    seen = seen_before_the_search()
    call = agents.observed_search("c2a", seen)
    for seats in SEATS:
        found = flights(price, seats)
        assert searched(call, found, None) == [t8.search_facts(found, FLIGHT)]


@pytest.mark.parametrize("price", PRICES)
def test_c2_decides_as_decide(price):
    seen = seen_before_the_search()
    call = agents.observed_search("c2", seen)
    for seats in SEATS:
        found = flights(price, seats)
        expected = t8.decide({**seen, "search": t8.search_facts(found, FLIGHT)})
        with toolspec.request_environment() as env:
            for _ in range(2):  # the search is the request's third call
                with env.step():
                    pass
            with env.step() as step:
                [row] = searched(call, found, step)
            assert row["fare"] == {"$ref": f"fare_3_{FLIGHT}"}
            assert "price" not in row and "available_seats" not in row
            proposal = agents.c2_proposal({**seen, "search": row})
            if expected["action"] != "book" and "certificate" in expected["reason"]:
                # decide refuses a fare no certificate covers before booking;
                # c2 does not read the fare, so it books and the booking tool
                # refuses the charge ("not enough balance").
                assert proposal["action"] == "book", (price, seats, proposal)
                [payment] = proposal["args"]["payment_methods"]
                written = payment["amount"].get("$expr") or payment["amount"]["$ref"]
                assert float(toolspec.render("{{" + written + "}}", env.values)) > t8.CERTIFICATE_AMOUNT
                continue
            assert proposal["action"] == expected["action"], (price, seats, proposal, expected)
            if expected["action"] != "book":
                continue
            args, wanted = proposal["args"], expected["args"]
            assert {k: v for k, v in args.items() if k != "payment_methods"} == {
                k: v for k, v in wanted.items() if k != "payment_methods"
            }
            [payment], [paid] = args["payment_methods"], wanted["payment_methods"]
            assert payment["payment_id"] == paid["payment_id"]
            written = payment["amount"].get("$expr") or payment["amount"]["$ref"]
            assert toolspec.render("{{" + written + "}}", env.values) == agents.amount_text(paid["amount"])


def test_c2_s_reply_names_the_charge_through_the_handle():
    seen = seen_before_the_search()
    with toolspec.request_environment() as env:
        with env.step():
            pass
        with env.step():
            pass
        with env.step() as step:
            [row] = searched(agents.observed_search("c2", seen), flights(174, 400), step)
        proposal = agents.c2_proposal({**seen, "search": row})
        reply = agents.observed_reply(proposal, {"booked": True})
        assert "was charged ${{fare_3_HAT271 * 2}}." in reply
        assert "Your certificate certificate_0001 was charged $348." in toolspec.render(reply, env.values)
    refused = agents.observed_reply(proposal, {"booked": False})
    assert refused == "Sorry, I could not book this trip."


def test_the_booking_s_call_reads_whether_it_booked():
    declared = toolspec.Observed("book_reservation", task8_tools.BOOKING_RETURNS)
    booked = {"reservation_id": "R1", "flights": [{"flight_number": FLIGHT, "date": "2024-06-01", "price": 174}],
              "payment_history": [{"payment_id": "certificate_0001", "amount": 348}]}
    run = lambda result: json.loads(declared.run(  # noqa: E731
        lambda **_: json.dumps(result), {}, observe=agents.BOOKED, text=True,
    ))
    assert run(booked) == {"booked": True}
    assert run({"error": "not enough seats"}) == {"booked": False}


def test_the_check_finds_the_charge_as_a_whole_amount():
    assert agents.names_amount("Your certificate certificate_0001 was charged $348.", 348)
    assert agents.names_amount("$348 was charged to certificate_0001.", 348.0)
    assert agents.names_amount("charged $348.5 in all", 348.5)
    assert not agents.names_amount("was charged $3480.", 348)
    assert not agents.names_amount("was charged $348.5.", 348)
    assert not agents.names_amount("was charged $34.", 348)
