"""
Task 8's b_oltp: three short airline transactions that run beside the
agent workers (premise_bench.b_oltp runs them), and b_oltp's check.

Each transaction picks a request of the run's manifest uniformly and runs
on the row the agent books: HAT271 on the request's date in flight_dates.
So b_oltp's hot spots are the agents' (the policy's skew decides both),
and b_oltp touches nothing else:

- seat_hold (revenue management closes or reopens seats; TPC-C
  New-Order's stock update): holds or releases HOLD_STEP economy seats.
  The seats each row holds are kept here, from 0 to HOLD_LIMIT; the
  direction is drawn 50/50, and a row at 0 can only hold, at HOLD_LIMIT
  only release. A hold is a conditional update (available_economy >=
  HOLD_STEP); with fewer seats left it changes nothing and is skipped. A
  release gives back only what was held, so a row never has more seats
  than it started with.
- price_change (revenue management reprices; TPC-C Payment's read and
  update of an amount): reads the economy price FOR UPDATE and moves it
  one step up or down its ladder, PRICE_STEPS times the template price
  (rounded half up), bouncing at either end. With the fine price grid
  (the spec's "price": "fine", for the optimizations' ablation) it moves
  the price by $1 to $5 instead, the step drawn from the thread's step
  sequence, within the ladder's lowest and highest price (a step that
  would leave them is taken the other way); the kinds, rows, directions and think times are drawn as
  with the ladder, so a fine run pairs with a ladder run of its seed.
- ops_retime (operations update the estimate; TPC-C Payment beside
  New-Order on the same row's other columns): sets the two estimated
  times to the scheduled times plus a delay of 0-120 minutes in steps of
  5. The agents read neither column; status is never changed.

Task8Workload is the workload b_oltp.Runner runs. prepare() makes the
runner for a run (its engine, SERIALIZABLE, a connection per thread, the
template prices and schedule loaded) before the start barrier; it takes
the spec's "price" ("ladder", the default, or "fine") out before the
framework checks the rest. summary() adds each row's lambda * d to the
runner's summary, and "price": "fine" to its spec in fine mode only, so a
ladder run's fields stay as they were; held()
gives business_check the seats each date holds at the end; check() is
b_oltp_check.

On SQL Server (TASK8_DATABASE_URL, task8_mssql.py) the transactions are
the same; the four statements in SQL below are T-SQL there, and an
error's code goes by SQL Server's error number (a deadlock victim is
40P01, a conflict on memory-optimized tables 40001), so both are retried
as on PostgreSQL. Under lock-based SERIALIZABLE a b_oltp transaction
waits for the locks of the agents' transactions on its row, however long
they hold them; b_oltp sets no lock timeout.
"""

from __future__ import annotations

import datetime as dt
import math
import random
from typing import Any

import sqlalchemy as sa

from premise_bench import b_oltp
from premise_bench import task8_common as common


KINDS = ("seat_hold", "price_change", "ops_retime")
DEFAULT_MIX = {"seat_hold": 34, "price_change": 33, "ops_retime": 33}

HOLD_STEP = 2  # seats a hold or a release moves: an agent books 2
HOLD_LIMIT = 20  # the most seats a row holds
PRICE_STEPS = (0.9, 1.0, 1.1, 1.2, 1.35)
PRICE_GRIDS = ("ladder", "fine")
FINE_STEP_DOLLARS = 5  # the fine grid moves the price by 1 to this many dollars
DELAY_STEP_MINUTES = 5
MAX_DELAY_MINUTES = 120

# The flight_dates columns b_oltp may change (on the manifest's HAT271
# dates); every other column of every row stays as the template has it.
CHANGED_COLUMNS = ("available_economy", "price_economy", "estimated_departure_time_est", "estimated_arrival_time_est")
FLIGHT_DATES_COLUMNS = (
    "status", "available_business", "available_economy", "available_basic_economy",
    "price_business", "price_economy", "price_basic_economy",
    "estimated_departure_time_est", "estimated_arrival_time_est",
    "actual_departure_time_est", "actual_arrival_time_est",
)

# The statements that are PostgreSQL's own, the session's isolation level and
# how an error's code is read; task8_mssql.py has SQL Server's.
SQL = {
    "prices": sa.text(
        "SELECT date, price_economy FROM flight_dates "
        "WHERE flight_number = :flight AND date = ANY(:dates)"
    ),
    "hold": sa.text(
        "UPDATE flight_dates SET available_economy = available_economy - :step "
        "WHERE flight_number = :flight AND date = :date AND available_economy >= :step "
        "RETURNING available_economy"
    ),
    "release": sa.text(
        "UPDATE flight_dates SET available_economy = available_economy + :step "
        "WHERE flight_number = :flight AND date = :date RETURNING available_economy"
    ),
    "price": sa.text(
        "SELECT price_economy FROM flight_dates "
        "WHERE flight_number = :flight AND date = :date FOR UPDATE"
    ),
}
ISOLATION = "SERIALIZABLE"
CODE_OF = b_oltp.sqlstate
if common.MSSQL:
    from premise_bench import task8_mssql

    SQL, ISOLATION, CODE_OF = task8_mssql.B_OLTP_SQL, task8_mssql.B_OLTP_ISOLATION, common.sqlstate


def price_ladder(p0: int) -> list[int]:
    """The economy prices price_change moves between: PRICE_STEPS times p0, rounded half up."""

    return [int(math.floor(p0 * step + 0.5)) for step in PRICE_STEPS]


def fine_price(price: int, up: bool, step: int, low: int, high: int) -> int:
    """The fine grid's next price: step dollars up or down; a step that would
    leave low..high is taken the other way, so the price always moves, as at
    the ladder's ends."""

    moved = price + step if up else price - step
    if not low <= moved <= high:
        moved = price - step if up else price + step
    return moved


def shifted(date: str, scheduled: str, minutes: int) -> str:
    """A scheduled time ("19:00:00", "+1" for the next day) on date, plus minutes, as db.json writes it."""

    clock, plus, days = scheduled.partition("+")
    moment = dt.datetime.fromisoformat(f"{date}T{clock}")
    moment += dt.timedelta(days=int(days) if plus else 0, minutes=minutes)
    return moment.isoformat()


# ============================================================
# The workload
# ============================================================

class Task8Workload:
    """The three transactions on the manifest's HAT271 rows, and the seats each row holds."""

    kinds = KINDS

    def __init__(self, manifest: dict[str, Any], price: str = "ladder") -> None:
        if price not in PRICE_GRIDS:
            raise ValueError(f"price {price!r}: one of {', '.join(PRICE_GRIDS)}")
        self.price = price
        self.requests = list(manifest["requests"])
        self.groups = {r["date"]: r["target_group"] for r in self.requests}
        self.dates = sorted(self.groups)
        self.held = {date: 0 for date in self.dates}
        self.holds = {date: 0 for date in self.dates}
        self.releases = {date: 0 for date in self.dates}
        self.retimed: dict[str, list[str]] = {}
        self.ladders: dict[str, list[int]] = {}
        self.schedule: tuple[str, str] | None = None

    def prepare(self, conn: sa.Connection) -> None:
        """The template prices and HAT271's schedule, read before the run (the database was just reset)."""

        prices = dict(conn.execute(
            SQL["prices"], {"flight": common.TARGET_FLIGHT, "dates": self.dates}
        ).all())
        missing = [date for date in self.dates if prices.get(date) is None]
        if missing:
            raise RuntimeError(f"no {common.TARGET_FLIGHT} economy price on {missing}")
        self.ladders = {date: price_ladder(prices[date]) for date in self.dates}
        departure, arrival = conn.execute(
            sa.text(
                "SELECT scheduled_departure_time_est, scheduled_arrival_time_est "
                "FROM flights WHERE flight_number = :flight"
            ),
            {"flight": common.TARGET_FLIGHT},
        ).one()
        self.schedule = (departure, arrival)

    def rows(self) -> list[str]:
        return list(self.dates)

    def draw(
        self, kind: str, row_rng: random.Random, params_rng: random.Random,
        step_rng: random.Random | None = None,
    ) -> tuple[str, dict[str, Any], dict[str, Any]]:
        req = row_rng.choice(self.requests)
        if kind == "seat_hold":
            params: dict[str, Any] = {"direction": "hold" if params_rng.random() < 0.5 else "release"}
        elif kind == "price_change":
            params = {"direction": "up" if params_rng.random() < 0.5 else "down"}
            if self.price == "fine":
                assert step_rng is not None, "the fine grid draws its steps from the step sequence"
                params["step"] = step_rng.randint(1, FINE_STEP_DOLLARS)
        else:
            params = {"delay_minutes": params_rng.randrange(0, MAX_DELAY_MINUTES + 1, DELAY_STEP_MINUTES)}
        return req["date"], {"group": req["target_group"]}, params

    def execute(self, conn: sa.Connection, kind: str, row: str, params: dict[str, Any]) -> b_oltp.Outcome:
        return {"seat_hold": seat_hold, "price_change": price_change, "ops_retime": ops_retime}[kind](
            self, conn, row, params
        )

    def committed(self, kind: str, row: str, outcome: b_oltp.Outcome) -> None:
        if kind == "seat_hold":
            self.held[row] += outcome.effect
            if outcome.effect > 0:
                self.holds[row] += 1
            else:
                self.releases[row] += 1
        elif kind == "ops_retime":
            self.retimed[row] = list(outcome.effect)

    def row_state(self, row: str) -> dict[str, Any]:
        return {
            "group": self.groups[row],
            "held": self.held[row],
            "holds": self.holds[row],
            "releases": self.releases[row],
            "retimed": self.retimed.get(row),
        }


def seat_hold(workload: Task8Workload, conn: sa.Connection, date: str, params: dict[str, Any]) -> b_oltp.Outcome:
    held = workload.held[date]
    direction = params["direction"]
    if held <= 0:
        direction = "hold"
    elif held >= HOLD_LIMIT:
        direction = "release"
    if direction == "hold":
        left = conn.execute(
            SQL["hold"], {"step": HOLD_STEP, "flight": common.TARGET_FLIGHT, "date": date}
        ).scalar_one_or_none()
        if left is None:
            return b_oltp.Outcome("skipped", {"direction": "hold"})
        return b_oltp.Outcome("committed", {"direction": "hold", "seats_after": left}, effect=HOLD_STEP)
    left = conn.execute(
        SQL["release"], {"step": HOLD_STEP, "flight": common.TARGET_FLIGHT, "date": date}
    ).scalar_one()
    return b_oltp.Outcome("committed", {"direction": "release", "seats_after": left}, effect=-HOLD_STEP)


def price_change(workload: Task8Workload, conn: sa.Connection, date: str, params: dict[str, Any]) -> b_oltp.Outcome:
    price = conn.execute(SQL["price"], {"flight": common.TARGET_FLIGHT, "date": date}).scalar_one()
    ladder = workload.ladders[date]
    if workload.price == "fine":
        low, high = ladder[0], ladder[-1]
        if not low <= price <= high:
            raise RuntimeError(f"{common.TARGET_FLIGHT} on {date}: price {price} is not in its range [{low}, {high}]")
        new = fine_price(price, params["direction"] == "up", params["step"], low, high)
    else:
        if price not in ladder:
            raise RuntimeError(f"{common.TARGET_FLIGHT} on {date}: price {price} is not on its ladder {ladder}")
        level = ladder.index(price) + (1 if params["direction"] == "up" else -1)
        if level < 0:
            level = 1
        elif level >= len(ladder):
            level = len(ladder) - 2
        new = ladder[level]
    conn.execute(
        sa.text(
            "UPDATE flight_dates SET price_economy = :price "
            "WHERE flight_number = :flight AND date = :date"
        ),
        {"price": new, "flight": common.TARGET_FLIGHT, "date": date},
    )
    return b_oltp.Outcome("committed", {"price_from": price, "price_to": new})


def ops_retime(workload: Task8Workload, conn: sa.Connection, date: str, params: dict[str, Any]) -> b_oltp.Outcome:
    assert workload.schedule is not None, "prepare() loads the schedule"
    departure = shifted(date, workload.schedule[0], params["delay_minutes"])
    arrival = shifted(date, workload.schedule[1], params["delay_minutes"])
    conn.execute(
        sa.text(
            "UPDATE flight_dates SET estimated_departure_time_est = :departure, "
            "estimated_arrival_time_est = :arrival "
            "WHERE flight_number = :flight AND date = :date"
        ),
        {"departure": departure, "arrival": arrival, "flight": common.TARGET_FLIGHT, "date": date},
    )
    return b_oltp.Outcome("committed", {"departure": departure, "arrival": arrival}, effect=(departure, arrival))


# ============================================================
# A run's b_oltp
# ============================================================

def engine(threads: int) -> sa.Engine:
    """b_oltp's own engine on the business database: SERIALIZABLE, a connection per thread."""

    return sa.create_engine(
        common.database_url(common.TASK8_DATABASE),
        pool_size=max(threads, 1),
        max_overflow=0,
        isolation_level=ISOLATION,
    )


def prepare(manifest: dict[str, Any], spec: dict[str, Any]) -> b_oltp.Runner:
    """The runner of a run, its threads connected and waiting for start() (before the barrier)."""

    price = spec.get("price", "ladder")
    checked = b_oltp.Spec.from_dict({k: v for k, v in spec.items() if k != "price"}, KINDS)
    workload = Task8Workload(manifest, price)
    made = engine(checked.threads)
    with made.connect() as conn:
        workload.prepare(conn)
    runner = b_oltp.Runner(checked, workload, made, seed=manifest["seed"], code_of=CODE_OF)
    runner.prepare()
    return runner


def summary(runner: b_oltp.Runner, reasoning_seconds: float) -> dict[str, Any]:
    """The runner's summary, each row's lambda * d (all writes, and seat_hold + price_change only) and the hottest row."""

    result = runner.summary()
    if getattr(runner.workload, "price", "ladder") == "fine":
        result["spec"]["price"] = "fine"
    seconds = result["seconds"]
    for row in result["rows"].values():
        changing = row["committed"]["seat_hold"] + row["committed"]["price_change"]
        row["lambda_d"] = round(row["lambda"] * reasoning_seconds, 6) if row["lambda"] is not None else None
        row["lambda_d_changing"] = round(changing / seconds * reasoning_seconds, 6) if seconds > 0 else None
    if result["rows"]:
        date, hottest = max(result["rows"].items(), key=lambda item: (item[1]["writes"], item[0]))
        result["hottest"] = {
            "date": date, "group": hottest["group"], "lambda": hottest["lambda"],
            "lambda_d": hottest["lambda_d"], "lambda_d_changing": hottest["lambda_d_changing"],
        }
    result["reasoning_seconds"] = reasoning_seconds
    return result


def held(result: dict[str, Any]) -> dict[str, int]:
    """The seats each date holds at the end of the run (business_check's seat equation)."""

    return {date: row["held"] for date, row in result["rows"].items()}


def _flight_dates(database: str) -> dict[tuple[str, str], dict[str, Any]]:
    url = common.database_url(database)
    made = sa.create_engine(url)
    try:
        with made.connect() as conn:
            return {
                (row["flight_number"], row["date"]): dict(row)
                for row in conn.execute(sa.text(
                    f"SELECT flight_number, date, {', '.join(FLIGHT_DATES_COLUMNS)} FROM flight_dates"
                )).mappings()
            }
    finally:
        made.dispose()


def check(database: str, manifest: dict[str, Any], result: dict[str, Any]) -> list[str]:
    """
    b_oltp_check, each problem as a sentence: every row holds 0 to
    HOLD_LIMIT seats, HOLD_STEP times its committed holds minus releases;
    every manifest date's HAT271 economy price is on its ladder (from the
    template's price), or with the fine grid within the ladder's lowest
    and highest price; its estimated times are the last committed
    ops_retime's, or the template's without one; and every other column of
    every flight_dates row is as the template has it.
    """

    problems: list[str] = []
    fine = result.get("spec", {}).get("price") == "fine"
    now = _flight_dates(database)
    template = _flight_dates(common.TASK8_TEMPLATE)
    dates = {r["date"] for r in manifest["requests"]}

    for date, row in sorted(result["rows"].items()):
        if not 0 <= row["held"] <= HOLD_LIMIT:
            problems.append(f"{common.TARGET_FLIGHT} on {date}: holds {row['held']} seats, not 0 to {HOLD_LIMIT}")
        if row["held"] != HOLD_STEP * (row["holds"] - row["releases"]):
            problems.append(
                f"{common.TARGET_FLIGHT} on {date}: holds {row['held']} seats, but committed "
                f"{row['holds']} holds and {row['releases']} releases"
            )

    for key, before in sorted(template.items()):
        after = now.get(key)
        if after is None:
            problems.append(f"{key[0]} on {key[1]}: row missing")
            continue
        target = key[0] == common.TARGET_FLIGHT and key[1] in dates
        for column in FLIGHT_DATES_COLUMNS:
            if target and column in CHANGED_COLUMNS:
                continue
            if after[column] != before[column]:
                problems.append(f"{key[0]} on {key[1]}: {column} {after[column]!r}, the template has {before[column]!r}")
        if not target:
            continue
        ladder = price_ladder(before["price_economy"])
        if fine:
            if not ladder[0] <= after["price_economy"] <= ladder[-1]:
                problems.append(
                    f"{key[0]} on {key[1]}: price {after['price_economy']} is not in its range "
                    f"[{ladder[0]}, {ladder[-1]}]"
                )
        elif after["price_economy"] not in ladder:
            problems.append(f"{key[0]} on {key[1]}: price {after['price_economy']} is not on its ladder {ladder}")
        retimed = (result["rows"].get(key[1]) or {}).get("retimed")
        expected = retimed or [before["estimated_departure_time_est"], before["estimated_arrival_time_est"]]
        found = [after["estimated_departure_time_est"], after["estimated_arrival_time_est"]]
        if found != list(expected):
            problems.append(f"{key[0]} on {key[1]}: estimated times {found}, expected {list(expected)}")
    extra = sorted(set(now) - set(template))
    if extra:
        problems.append(f"flight_dates rows not in the template: {extra[:5]}")
    return problems
