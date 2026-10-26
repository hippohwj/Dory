"""τ²'s airline domain on SQL tables, for Dory's db steps.

The tables are those of tau-bench/src/premise_bench/airline_to_odbc.py, with
two columns more that keep the order τ² shows: user_payment_methods.
method_index (the order of a user's payment methods) and
reservations.user_index (the order of a user's reservation IDs). Columns
that take a model's free text are TEXT, so that no value τ² accepts is too
long for them.

    users, user_payment_methods, user_saved_passengers     User
    flights, flight_dates                                  Flight
    reservations, reservation_flights,                     Reservation
        reservation_passengers, reservation_payments

SQLAirlineTools are τ²'s AirlineTools on these tables. For each tool call it
reads the rows the call can look at into a FlightDB of their own, runs
τ²'s own tool method on it, and writes back the rows that changed, only
when the method returns. So a tool's result, its error message and its
writes are τ²'s; only where the data live differs. A key a tool resolves
(a user, reservation or flight ID) is read as τ² resolves it: the exact
key, else the stripped key, else every key that matches it folded, so the
FlightDB holds every row τ²'s resolution could pick.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Optional

import sqlalchemy as sa
from dory import DoryError
from tau2.domains.airline.data_model import FlightDB
from tau2.domains.airline.tools import AirlineTools, _resolve_key_folded

Rows = dict[str, dict[tuple[Any, ...], dict[str, Any]]]

CABINS = ("basic_economy", "economy", "business")
# τ²'s IDs for new reservations, in the order it tries them.
NEW_RESERVATION_IDS = ("HATHAT", "HATHAU", "HATHAV")


def tables(schema: Optional[str] = None) -> AirlineTables:
    """The airline tables, in schema (None: the connection's default)."""
    return AirlineTables(schema)


class AirlineTables:
    """The nine airline tables in one schema, parents before children."""

    def __init__(self, schema: Optional[str]) -> None:
        self.schema = schema
        m = sa.MetaData(schema=schema)
        self.metadata = m
        prefix = f"{schema}." if schema else ""

        def fk(table: str, column: str) -> sa.ForeignKey:
            return sa.ForeignKey(f"{prefix}{table}.{column}")

        S = sa.String(255)
        self.users = sa.Table(
            "users", m,
            sa.Column("user_id", S, primary_key=True),
            sa.Column("first_name", sa.Text, nullable=False),
            sa.Column("last_name", sa.Text, nullable=False),
            sa.Column("address1", sa.Text, nullable=False),
            sa.Column("address2", sa.Text),
            sa.Column("city", sa.Text, nullable=False),
            sa.Column("country", sa.Text, nullable=False),
            sa.Column("state", sa.Text, nullable=False),
            sa.Column("zip", sa.Text, nullable=False),
            sa.Column("email", sa.Text, nullable=False),
            sa.Column("dob", sa.String(32), nullable=False),
            sa.Column("membership", sa.String(64), nullable=False),
        )
        self.user_payment_methods = sa.Table(
            "user_payment_methods", m,
            sa.Column("user_id", S, fk("users", "user_id"), primary_key=True),
            sa.Column("payment_method_id", S, primary_key=True),
            sa.Column("method_index", sa.Integer, nullable=False),
            sa.Column("source", sa.String(64), nullable=False),
            sa.Column("brand", sa.String(64)),
            sa.Column("last_four", sa.String(16)),
            sa.Column("amount", sa.Double),
        )
        self.user_saved_passengers = sa.Table(
            "user_saved_passengers", m,
            sa.Column("user_id", S, fk("users", "user_id"), primary_key=True),
            sa.Column("passenger_index", sa.Integer, primary_key=True),
            sa.Column("first_name", sa.Text, nullable=False),
            sa.Column("last_name", sa.Text, nullable=False),
            sa.Column("dob", sa.String(32), nullable=False),
        )
        self.flights = sa.Table(
            "flights", m,
            sa.Column("flight_number", S, primary_key=True),
            sa.Column("origin", sa.String(32), nullable=False),
            sa.Column("destination", sa.String(32), nullable=False),
            sa.Column("scheduled_departure_time_est", sa.String(64), nullable=False),
            sa.Column("scheduled_arrival_time_est", sa.String(64), nullable=False),
        )
        self.flight_dates = sa.Table(
            "flight_dates", m,
            sa.Column("flight_number", S, fk("flights", "flight_number"), primary_key=True),
            sa.Column("date", sa.String(32), primary_key=True),
            sa.Column("status", sa.String(64), nullable=False),
            sa.Column("available_business", sa.Integer),
            sa.Column("available_economy", sa.Integer),
            sa.Column("available_basic_economy", sa.Integer),
            sa.Column("price_business", sa.Integer),
            sa.Column("price_economy", sa.Integer),
            sa.Column("price_basic_economy", sa.Integer),
            sa.Column("estimated_departure_time_est", sa.String(64)),
            sa.Column("estimated_arrival_time_est", sa.String(64)),
            sa.Column("actual_departure_time_est", sa.String(64)),
            sa.Column("actual_arrival_time_est", sa.String(64)),
        )
        self.reservations = sa.Table(
            "reservations", m,
            sa.Column("reservation_id", S, primary_key=True),
            sa.Column("user_id", S, fk("users", "user_id"), nullable=False),
            sa.Column("user_index", sa.Integer, nullable=False),
            sa.Column("origin", sa.Text, nullable=False),
            sa.Column("destination", sa.Text, nullable=False),
            sa.Column("flight_type", sa.String(64), nullable=False),
            sa.Column("cabin", sa.String(64), nullable=False),
            sa.Column("created_at", sa.String(64), nullable=False),
            sa.Column("total_baggages", sa.Integer, nullable=False),
            sa.Column("nonfree_baggages", sa.Integer, nullable=False),
            sa.Column("insurance", sa.String(64), nullable=False),
            sa.Column("status", sa.String(64)),
            sa.Index(None, "user_id"),
        )
        self.reservation_flights = sa.Table(
            "reservation_flights", m,
            sa.Column("reservation_id", S, fk("reservations", "reservation_id"), primary_key=True),
            sa.Column("flight_index", sa.Integer, primary_key=True),
            sa.Column("flight_number", S, fk("flights", "flight_number"), nullable=False),
            sa.Column("origin", sa.Text, nullable=False),
            sa.Column("destination", sa.Text, nullable=False),
            sa.Column("date", sa.String(32), nullable=False),
            sa.Column("price", sa.Integer, nullable=False),
        )
        self.reservation_passengers = sa.Table(
            "reservation_passengers", m,
            sa.Column("reservation_id", S, fk("reservations", "reservation_id"), primary_key=True),
            sa.Column("passenger_index", sa.Integer, primary_key=True),
            sa.Column("first_name", sa.Text, nullable=False),
            sa.Column("last_name", sa.Text, nullable=False),
            sa.Column("dob", sa.Text, nullable=False),
        )
        self.reservation_payments = sa.Table(
            "reservation_payments", m,
            sa.Column("reservation_id", S, fk("reservations", "reservation_id"), primary_key=True),
            sa.Column("payment_index", sa.Integer, primary_key=True),
            sa.Column("payment_id", S, nullable=False),
            sa.Column("amount", sa.Integer, nullable=False),
        )

    @property
    def ordered(self) -> list[sa.Table]:
        """Parents before children: the order to create and insert in."""
        return [
            self.users, self.user_payment_methods, self.user_saved_passengers,
            self.flights, self.flight_dates,
            self.reservations, self.reservation_flights,
            self.reservation_passengers, self.reservation_payments,
        ]

    def table(self, name: str) -> sa.Table:
        return getattr(self, name)


def _key(table: sa.Table, row: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(row[c.name] for c in table.primary_key.columns)


# --- entities as rows ------------------------------------------------------------


@dataclass
class Order:
    """The order columns of the rows read, kept when rows are written back."""

    methods: dict[tuple[str, str], int] = field(default_factory=dict)  # (user, method) → index
    reservations: dict[str, int] = field(default_factory=dict)  # reservation → user_index


def db_rows(t: AirlineTables, db: FlightDB, order: Optional[Order] = None) -> Rows:
    """Every row of the entities in db. Without order, the order columns are
    the positions in db; with it, rows that were read keep theirs and new
    entries go after them, in τ²'s order."""
    fresh = order is None
    order = order or Order()
    rows: Rows = {table.name: {} for table in t.ordered}

    def add(table: sa.Table, row: dict[str, Any]) -> None:
        rows[table.name][_key(table, row)] = row

    for user in db.users.values():
        u = user.model_dump()
        add(t.users, {
            "user_id": u["user_id"],
            "first_name": u["name"]["first_name"], "last_name": u["name"]["last_name"],
            **{k: u["address"][k] for k in ("address1", "address2", "city", "country", "state", "zip")},
            "email": u["email"], "dob": u["dob"], "membership": u["membership"],
        })
        methods = u["payment_methods"]
        nxt = max((order.methods.get((u["user_id"], m), -1) for m in methods), default=-1) + 1
        for i, (method_id, method) in enumerate(methods.items()):
            if fresh:
                index = i
            elif (u["user_id"], method_id) in order.methods:
                index = order.methods[(u["user_id"], method_id)]
            else:
                index, nxt = nxt, nxt + 1
            add(t.user_payment_methods, {
                "user_id": u["user_id"], "payment_method_id": method_id, "method_index": index,
                "source": method["source"], "brand": method.get("brand"),
                "last_four": method.get("last_four"), "amount": method.get("amount"),
            })
        for i, p in enumerate(u["saved_passengers"]):
            add(t.user_saved_passengers, {"user_id": u["user_id"], "passenger_index": i, **p})
    owners = {rid: (user.user_id, i) for user in db.users.values() for i, rid in enumerate(user.reservations)}
    for reservation in db.reservations.values():
        r = reservation.model_dump()
        rid = r["reservation_id"]
        user_index = None if fresh else order.reservations.get(rid)
        if user_index is None:
            user_index = owners[rid][1]  # a new reservation's owner was read with it
        add(t.reservations, {
            "reservation_id": rid, "user_id": r["user_id"], "user_index": user_index,
            **{k: r[k] for k in ("origin", "destination", "flight_type", "cabin", "created_at",
                                 "total_baggages", "nonfree_baggages", "insurance", "status")},
        })
        for i, f in enumerate(r["flights"]):
            add(t.reservation_flights, {"reservation_id": rid, "flight_index": i, **f})
        for i, p in enumerate(r["passengers"]):
            add(t.reservation_passengers, {"reservation_id": rid, "passenger_index": i, **p})
        for i, p in enumerate(r["payment_history"]):
            add(t.reservation_payments, {"reservation_id": rid, "payment_index": i, **p})
    for flight in db.flights.values():
        f = flight.model_dump()
        add(t.flights, {k: f[k] for k in (
            "flight_number", "origin", "destination",
            "scheduled_departure_time_est", "scheduled_arrival_time_est")})
        for date, status in f["dates"].items():
            add(t.flight_dates, _date_row(f["flight_number"], date, status))
    return rows


def _date_row(flight_number: str, date: str, status: Mapping[str, Any]) -> dict[str, Any]:
    seats = status.get("available_seats") or {}
    prices = status.get("prices") or {}
    row = {"flight_number": flight_number, "date": date, "status": status["status"]}
    for cabin in CABINS:
        row[f"available_{cabin}"] = seats.get(cabin)
        row[f"price_{cabin}"] = prices.get(cabin)
    for k in ("estimated_departure_time_est", "estimated_arrival_time_est",
              "actual_departure_time_est", "actual_arrival_time_est"):
        row[k] = status.get(k)
    return row


def _date_status(row: Mapping[str, Any]) -> dict[str, Any]:
    status: dict[str, Any] = {"status": row["status"]}
    if row["status"] == "available":
        status["available_seats"] = {c: row[f"available_{c}"] for c in CABINS}
        status["prices"] = {c: row[f"price_{c}"] for c in CABINS}
    for k in ("estimated_departure_time_est", "estimated_arrival_time_est",
              "actual_departure_time_est", "actual_arrival_time_est"):
        if row[k] is not None:
            status[k] = row[k]
    return status


def _method(row: Mapping[str, Any]) -> dict[str, Any]:
    method: dict[str, Any] = {"source": row["source"], "id": row["payment_method_id"]}
    if row["source"] == "credit_card":
        method.update(brand=row["brand"], last_four=row["last_four"])
    else:
        method["amount"] = row["amount"]
    return method


# --- reading ----------------------------------------------------------------------


class Reader:
    """Reads entities into a FlightDB of their own, and the order columns of
    the rows it read."""

    def __init__(self, conn: Any, t: AirlineTables) -> None:
        self.conn = conn
        self.t = t
        self.order = Order()
        self.users: dict[str, dict[str, Any]] = {}
        self.reservations: dict[str, dict[str, Any]] = {}
        self.flights: dict[str, dict[str, Any]] = {}  # with the dates read so far

    def db(self) -> FlightDB:
        return FlightDB.model_validate({
            "flights": {k: self.flights[k] for k in sorted(self.flights)},
            "users": self.users,
            "reservations": self.reservations,
        })

    def _all(self, query: Any) -> list[dict[str, Any]]:
        return [dict(r._mapping) for r in self.conn.execute(query)]

    def resolve(self, table: sa.Table, column: str, key: Any) -> list[str]:
        """The keys τ²'s _resolve_key_folded can pick for key: the exact key,
        else the stripped one, else every key that matches it folded."""
        if not isinstance(key, str):
            return []
        col = table.c[column]
        for candidate in dict.fromkeys((key, key.strip())):
            if self.conn.execute(sa.select(col).where(col == candidate)).first() is not None:
                return [candidate]
        every = [r[0] for r in self.conn.execute(sa.select(col))]
        return [k for k in every if _resolve_key_folded({k: None}, key) == k]

    def user(self, key: Any) -> None:
        for user_id in self.resolve(self.t.users, "user_id", key):
            self._read_user(user_id)

    def _read_user(self, user_id: str) -> None:
        if user_id in self.users:
            return
        t = self.t
        [u] = self._all(sa.select(t.users).where(t.users.c.user_id == user_id))
        methods = self._all(
            sa.select(t.user_payment_methods)
            .where(t.user_payment_methods.c.user_id == user_id)
            .order_by(t.user_payment_methods.c.method_index))
        passengers = self._all(
            sa.select(t.user_saved_passengers)
            .where(t.user_saved_passengers.c.user_id == user_id)
            .order_by(t.user_saved_passengers.c.passenger_index))
        owned = self._all(
            sa.select(t.reservations.c.reservation_id, t.reservations.c.user_index)
            .where(t.reservations.c.user_id == user_id)
            .order_by(t.reservations.c.user_index))
        for m in methods:
            self.order.methods[(user_id, m["payment_method_id"])] = m["method_index"]
        for r in owned:
            self.order.reservations[r["reservation_id"]] = r["user_index"]
        self.users[user_id] = {
            "user_id": u["user_id"],
            "name": {"first_name": u["first_name"], "last_name": u["last_name"]},
            "address": {k: u[k] for k in ("address1", "address2", "city", "country", "state", "zip")},
            "email": u["email"],
            "dob": u["dob"],
            "payment_methods": {m["payment_method_id"]: _method(m) for m in methods},
            "saved_passengers": [
                {k: p[k] for k in ("first_name", "last_name", "dob")} for p in passengers
            ],
            "membership": u["membership"],
            "reservations": [r["reservation_id"] for r in owned],
        }

    def reservation(self, key: Any, with_owner: bool = False) -> None:
        for rid in self.resolve(self.t.reservations, "reservation_id", key):
            self._read_reservation(rid)
            if with_owner:
                self._read_user(self.reservations[rid]["user_id"])

    def exact_reservations(self, keys: Iterable[str]) -> None:
        """The reservations with these exact IDs that exist."""
        col = self.t.reservations.c.reservation_id
        for row in self.conn.execute(sa.select(col).where(col.in_(list(keys)))):
            self._read_reservation(row[0])

    def _read_reservation(self, rid: str) -> None:
        if rid in self.reservations:
            return
        t = self.t
        [r] = self._all(sa.select(t.reservations).where(t.reservations.c.reservation_id == rid))
        self.order.reservations[rid] = r["user_index"]

        def children(table: sa.Table, index: str, keep: tuple[str, ...]) -> list[dict[str, Any]]:
            rows = self._all(
                sa.select(table).where(table.c.reservation_id == rid).order_by(table.c[index]))
            return [{k: row[k] for k in keep} for row in rows]

        self.reservations[rid] = {
            **{k: r[k] for k in ("reservation_id", "user_id", "origin", "destination",
                                 "flight_type", "cabin")},
            "flights": children(t.reservation_flights, "flight_index",
                                ("flight_number", "origin", "destination", "date", "price")),
            "passengers": children(t.reservation_passengers, "passenger_index",
                                   ("first_name", "last_name", "dob")),
            "payment_history": children(t.reservation_payments, "payment_index",
                                        ("payment_id", "amount")),
            **{k: r[k] for k in ("created_at", "total_baggages", "nonfree_baggages",
                                 "insurance", "status")},
        }

    def flight(self, key: Any, dates: Iterable[Any]) -> None:
        """A flight τ² resolves from key, with those of its dates that exist."""
        wanted = [d for d in dates if isinstance(d, str)]
        for number in self.resolve(self.t.flights, "flight_number", key):
            self._read_flights(self.t.flights.c.flight_number == number, wanted)

    def search(self, *, origin: Any = None, destination: Any = None, dates: Iterable[str]) -> None:
        """The flights from origin and to destination (None: any), with the
        given dates that exist, as τ²'s flight search looks at them."""
        if any(v is not None and not isinstance(v, str) for v in (origin, destination)):
            return  # τ² compares it with the airport codes and finds nothing
        f = self.t.flights.c
        where = sa.true()
        if origin is not None:
            where = sa.and_(where, f.origin == origin)
        if destination is not None:
            where = sa.and_(where, f.destination == destination)
        wanted = [d for d in dates if isinstance(d, str)]
        d = self.t.flight_dates.c
        has_date = sa.exists().where(d.flight_number == f.flight_number, d.date.in_(wanted))
        self._read_flights(sa.and_(where, has_date), wanted)

    def _read_flights(self, where: Any, dates: list[str]) -> None:
        t = self.t
        for f in self._all(sa.select(t.flights).where(where).order_by(t.flights.c.flight_number)):
            flight = self.flights.setdefault(f["flight_number"], {**f, "dates": {}})
            if not dates:
                continue
            for row in self._all(
                sa.select(t.flight_dates)
                .where(t.flight_dates.c.flight_number == f["flight_number"],
                       t.flight_dates.c.date.in_(dates))
                .order_by(t.flight_dates.c.date)
            ):
                flight["dates"][row["date"]] = _date_status(row)
            flight["dates"] = dict(sorted(flight["dates"].items()))

    def everything(self) -> None:
        """Every row: the whole database, in τ²'s order."""
        t = self.t
        for row in self._all(sa.select(t.users.c.user_id).order_by(t.users.c.user_id)):
            self._read_user(row["user_id"])
        rid = t.reservations.c.reservation_id
        for row in self._all(sa.select(rid).order_by(rid)):
            self._read_reservation(row["reservation_id"])
        dates = [r["date"] for r in self._all(sa.select(t.flight_dates.c.date).distinct())]
        self._read_flights(sa.true(), dates)


def load_db(conn: Any, t: AirlineTables) -> FlightDB:
    """The whole airline database as τ²'s FlightDB. Users and reservations
    come in the order of their keys, which τ² does not depend on."""
    reader = Reader(conn, t)
    reader.everything()
    return reader.db()


# --- writing ----------------------------------------------------------------------


def write_changes(conn: Any, t: AirlineTables, before: Rows, after: Rows) -> int:
    """Write the rows that differ between before and after: inserts parents
    first, deletes children first, updates only the columns that changed.
    Returns how many rows it wrote."""
    written = 0
    for table in reversed(t.ordered):
        old, new = before[table.name], after[table.name]
        for key in sorted(old.keys() - new.keys()):
            conn.execute(sa.delete(table).where(*_match(table, key)))
            written += 1
    for table in t.ordered:
        old, new = before[table.name], after[table.name]
        for key in sorted(new.keys() - old.keys()):
            conn.execute(sa.insert(table).values(**new[key]))
            written += 1
        for key in sorted(new.keys() & old.keys()):
            changed = {k: v for k, v in new[key].items() if old[key].get(k) != v}
            if changed:
                conn.execute(sa.update(table).where(*_match(table, key)).values(**changed))
                written += 1
    return written


def _match(table: sa.Table, key: tuple[Any, ...]) -> list[Any]:
    return [c == v for c, v in zip(table.primary_key.columns, key)]


def materialize(conn: Any, t: AirlineTables, db: FlightDB) -> None:
    """Create the airline tables (dropping old ones) and fill them from db."""
    if t.schema is not None and conn.dialect.name == "postgresql":
        conn.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{t.schema}"'))
    t.metadata.drop_all(conn)
    t.metadata.create_all(conn)
    rows = db_rows(t, db)
    for table in t.ordered:
        values = list(rows[table.name].values())
        if values:
            conn.execute(sa.insert(table), values)


def copy_tables(conn: Any, source: AirlineTables, target: AirlineTables) -> None:
    """Create target's tables and fill them with source's rows (PostgreSQL)."""
    conn.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{target.schema}"'))
    target.metadata.create_all(conn)
    for src, dst in zip(source.ordered, target.ordered):
        columns = [c.name for c in src.columns]
        conn.execute(sa.insert(dst).from_select(columns, sa.select(*src.columns)))


# --- the tools ----------------------------------------------------------------------


# Sees every tool call in this context: see observe().
_observer: ContextVar[Optional[Callable[[dict[str, Any]], None]]] = ContextVar(
    "dory_tau2_tool_observer", default=None
)


@contextmanager
def observe(callback: Callable[[dict[str, Any]], None]) -> Iterator[None]:
    """Hand callback each tool call that SQLAirlineTools answer in this
    context: its name and arguments, and the FlightDB it read before and
    after τ²'s method ran (model_dump), so that the call can be replayed on
    τ²'s in-memory tools. A tool call that fails on the database is not
    handed over."""
    token = _observer.set(callback)
    try:
        yield
    finally:
        _observer.reset(token)


class SQLAirlineTools(AirlineTools):
    """τ²'s AirlineTools on the airline tables. session() gives the
    connection or session to run on: inside a Dory workflow, the session of
    the running db step (dory_tau2.sql_session).

    τ²'s Environment turns every exception of a tool into an error reply. An
    error of the database or of Dory is not the tool's answer: the last one
    is kept in failure, for the caller to raise again."""

    def __init__(self, t: AirlineTables, session: Callable[[], Any]) -> None:
        super().__init__(FlightDB(flights={}, users={}, reservations={}))
        self.t = t
        self._session = session
        self.rows_written = 0
        self.failure: Optional[BaseException] = None

    def use_tool(self, tool_name: str, **kwargs: Any) -> Any:
        try:
            conn = self._session()
            reader = Reader(conn, self.t)
            if tool_name in self.tools:
                _read_for(reader, tool_name, kwargs)
            self.db = reader.db()
            observer = _observer.get()
            read = self.db.model_dump() if observer is not None else None
            before = db_rows(self.t, self.db, reader.order)
            try:
                result = super().use_tool(tool_name, **kwargs)
            except (sa.exc.SQLAlchemyError, DoryError):
                raise
            except Exception:
                self._observed(observer, tool_name, kwargs, read)  # τ²'s error reply
                raise
            self._observed(observer, tool_name, kwargs, read)
            self.rows_written += write_changes(
                conn, self.t, before, db_rows(self.t, self.db, reader.order))
            return result
        except (sa.exc.SQLAlchemyError, DoryError) as exc:
            self.failure = exc
            raise

    def _observed(self, observer: Any, name: str, arguments: dict[str, Any], read: Any) -> None:
        if observer is not None:
            observer({"name": name, "arguments": arguments, "before": read,
                      "after": self.db.model_dump()})


def _read_for(r: Reader, tool: str, kw: Mapping[str, Any]) -> None:
    """Read the rows τ²'s tool method can look at for these arguments. A
    malformed argument reads nothing for it; the method then fails on it as
    τ²'s does."""

    def items(name: str) -> list[Mapping[str, Any]]:
        value = kw.get(name)
        return [x for x in value if isinstance(x, Mapping)] if isinstance(value, list) else []

    if tool == "book_reservation":
        r.user(kw.get("user_id"))
        for f in items("flights"):
            r.flight(f.get("flight_number"), [f.get("date")])
        r.exact_reservations(NEW_RESERVATION_IDS)
    elif tool in ("cancel_reservation", "get_reservation_details", "update_reservation_passengers"):
        r.reservation(kw.get("reservation_id"))
    elif tool == "update_reservation_baggages":
        r.reservation(kw.get("reservation_id"), with_owner=True)
    elif tool == "update_reservation_flights":
        r.reservation(kw.get("reservation_id"), with_owner=True)
        for f in items("flights"):
            r.flight(f.get("flight_number"), [f.get("date")])
    elif tool in ("get_user_details", "send_certificate"):
        r.user(kw.get("user_id"))
    elif tool == "get_flight_status":
        r.flight(kw.get("flight_number"), [kw.get("date")])
    elif tool == "search_direct_flight":
        if {"origin", "destination", "date"} <= kw.keys():
            r.search(origin=kw["origin"], destination=kw["destination"], dates=[kw["date"]])
    elif tool == "search_onestop_flight":
        if {"origin", "destination", "date"} <= kw.keys() and isinstance(kw["date"], str):
            date = kw["date"]
            r.search(origin=kw["origin"], dates=[date])
            later = [date]
            try:
                later.append(f"2024-05-{int(date[-2:]) + 1}")  # τ²'s next day
            except ValueError:
                pass
            r.search(destination=kw["destination"], dates=later)
