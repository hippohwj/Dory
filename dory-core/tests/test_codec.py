"""The canonical bytes of what calls get and return (dory/_codec.py): plain JSON
is encoded without copies, and to the same bytes as the codec's own way."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from typing import Any

import pytest

from dory import DoryError, Reason
from dory._codec import Canonicalizer, Projector, TaggedJsonCodec


@pytest.mark.parametrize(
    "value",
    [
        {"b": [1, 2.5, None, True, "ä\n"], "a": {"z": {}, "y": []}},
        {"$t": "decimal", "v": "1"},
        [{"deep": [{"$t": 1}]}],
        (1, 2), {"t": (1,)}, [Decimal("1.10")], {"at": dt.datetime(2026, 1, 1)}, b"x",
        1e300, -0.0, 2**70, "", [], {},
    ],
)
def test_the_bytes_are_the_same(value: Any) -> None:
    codec, projector = TaggedJsonCodec(), Projector()
    canon = Canonicalizer(codec, projector, max_input_bytes=1 << 20, max_result_bytes=1 << 20)
    expected = json.dumps(
        codec._to_json(projector.project(value)),
        sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode()
    assert canon.input_bytes(value) == canon.result_bytes(value) == expected


def test_what_it_refuses_and_a_rule_for_dicts() -> None:
    def canon(projector: Projector) -> Canonicalizer:
        return Canonicalizer(TaggedJsonCodec(), projector, max_input_bytes=99, max_result_bytes=99)

    for value in ({1: 2}, float("nan"), [float("inf")]):
        with pytest.raises(DoryError) as refused:
            canon(Projector()).input_bytes(value)
        assert refused.value.reason is Reason.UNSUPPORTED
    projector = Projector()
    projector.register(dict, lambda d: sorted(d))
    assert canon(projector).input_bytes({"b": 1, "a": 2}) == b'["a","b"]'


def test_pydantic_model_classes_by_their_schema() -> None:
    pydantic = pytest.importorskip("pydantic")
    canon = Canonicalizer(
        TaggedJsonCodec(), Projector(), max_input_bytes=1 << 20, max_result_bytes=1 << 20
    )

    class Decision(pydantic.BaseModel):  # type: ignore[misc, name-defined]
        amount_cents: int

    class Decision2(pydantic.BaseModel):  # type: ignore[misc, name-defined]
        amount_cents: int

    class Other(pydantic.BaseModel):  # type: ignore[misc, name-defined]
        amount_cents: str

    Decision2.__name__ = "Decision"
    assert canon.input_bytes([Decision]) == canon.input_bytes([Decision2])
    assert canon.input_bytes([Decision]) != canon.input_bytes([Other])
