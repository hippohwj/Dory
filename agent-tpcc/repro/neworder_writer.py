"""Concurrent TPC-C NewOrder traffic on one district, like go-tpc's.

go-tpc spreads NewOrder over every (warehouse, district); the agent only
sees the share that lands on its own district, (W1, D1). This writer runs
exactly that share: NewOrder transactions on (W1, D1), each at PostgreSQL's
default isolation and committed at once, arriving as a Poisson process of
the given rate. Its customers and items avoid the agent's customer and the
items of that customer's latest order, so the only value of the agent's
reads that it changes is the district's d_next_o_id.

With include_items, every NewOrder also orders one of those items, so a
writer on another warehouse changes the stock rows the agent reads there.
"""

from __future__ import annotations

import random
import threading

import psycopg

from tpcc_schema import CUSTOMERS, ITEMS, psycopg_url


def new_order(conn: psycopg.Connection, rng: random.Random, w: int, d: int, c: int,
              items: list[int]) -> int:
    """One TPC-C NewOrder transaction, all lines supplied by warehouse w."""
    with conn.transaction():
        o_id = conn.execute(
            "SELECT d_next_o_id FROM district WHERE d_w_id = %s AND d_id = %s FOR UPDATE",
            (w, d),
        ).fetchone()[0]
        conn.execute(
            "UPDATE district SET d_next_o_id = d_next_o_id + 1 WHERE d_w_id = %s AND d_id = %s",
            (w, d),
        )
        conn.execute(
            "INSERT INTO orders VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP, NULL, %s, 1)",
            (o_id, d, w, c, len(items)),
        )
        conn.execute("INSERT INTO new_order VALUES (%s, %s, %s)", (o_id, d, w))
        for n, i in enumerate(items, start=1):
            qty = rng.randint(1, 10)
            price = conn.execute("SELECT i_price FROM item WHERE i_id = %s", (i,)).fetchone()[0]
            s_qty = conn.execute(
                "SELECT s_quantity FROM stock WHERE s_w_id = %s AND s_i_id = %s FOR UPDATE",
                (w, i),
            ).fetchone()[0]
            new_qty = s_qty - qty if s_qty >= qty + 10 else s_qty - qty + 91
            conn.execute(
                "UPDATE stock SET s_quantity = %s, s_ytd = s_ytd + %s,"
                " s_order_cnt = s_order_cnt + 1 WHERE s_w_id = %s AND s_i_id = %s",
                (new_qty, qty, w, i),
            )
            conn.execute(
                "INSERT INTO order_line VALUES (%s, %s, %s, %s, %s, %s, NULL, %s, %s, 'x')",
                (o_id, d, w, n, i, w, qty, price * qty),
            )
    return o_id


class NewOrderWriter:
    """NewOrder on (w, d) at rate per second, in a thread, until stopped."""

    def __init__(self, url: str, rate: float, *, w: int = 1, d: int = 1,
                 avoid_customer: int = 2, avoid_items: frozenset[int] = frozenset(),
                 include_items: tuple[int, ...] = (), seed: int = 11) -> None:
        self._url = psycopg_url(url)
        self._rate = rate
        self._w, self._d = w, d
        self._customers = [c for c in range(1, CUSTOMERS + 1) if c != avoid_customer]
        self._items = [i for i in range(1, ITEMS + 1) if i not in avoid_items]
        self._include = include_items
        self._rng = random.Random(seed)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.committed = 0
        self.failed = 0

    def start(self) -> NewOrderWriter:
        if self._rate > 0:
            self._thread = threading.Thread(target=self._run, name="neworder-writer", daemon=True)
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()

    def _run(self) -> None:
        with psycopg.connect(self._url) as conn:
            while not self._stop.wait(self._rng.expovariate(self._rate)):
                items = self._rng.sample(self._items, self._rng.randint(5, 15))
                if self._include:
                    items[-1] = self._rng.choice(self._include)
                try:
                    new_order(conn, self._rng, self._w, self._d,
                              self._rng.choice(self._customers), items)
                except psycopg.Error:
                    self.failed += 1
                else:
                    self.committed += 1
