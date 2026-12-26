"""toolspec.reduction: predicates and opaque variables of a declared tool, and
where their values are put in. The adapters' tests have whole programs."""

from __future__ import annotations

import json
from typing import Any

import pytest

from toolspec.reduction import Reduction, accepting_variables, filled, filled_item


class Kept(dict[str, Any]):
    """The transaction's variables."""

    def bind(self, name: str, value: Any) -> None:
        assert name not in self
        self[name] = value

    def variables(self) -> list[str]:
        return sorted(self)


def test_reducing_results_of_every_shape() -> None:
    def reduce(result: Any) -> Any:
        return Reduction({"cheap": "prices.economy < 200 && seats > 0"}, None).reduce(result, Kept())

    row = {"id": "a", "prices": {"economy": 174, "business": 500}, "seats": 3}
    less = {"id": "a", "prices": {"cheap": True, "business": 500}}
    assert reduce(row) == less
    assert reduce([row, {"error": "gone"}, 7]) == [less, {"error": "gone"}, 7]
    assert json.loads(reduce(json.dumps([row]))) == [less]
    assert reduce("no JSON") == "no JSON" and reduce(None) is None and reduce("7") == "7"

    assert Reduction({"seats": "seats >= 2"}, None).reduce({"seats": 3}, Kept()) == {"seats": True}
    with pytest.raises(ValueError, match="needs|number"):
        Reduction({"ok": "seats >= 2"}, None).reduce({"seats": "many"}, Kept())


def test_binding_a_field() -> None:
    """Each value gets a variable of its own; a null and a missing field none."""
    kept, bind = Kept(), Reduction(None, ["order_id"])
    rows = [{"order_id": 7, "n": 1}, {"order_id": 8}, {"order_id": None}, {"error": "gone"}]
    reduced = bind.reduce(rows, kept)
    assert reduced == [{"order_id": "$order_id", "n": 1}, {"order_id": "$order_id_2"}, *rows[2:]]
    assert kept == {"order_id": 7, "order_id_2": 8} and bind.variables_in(reduced) == set(kept)


def test_putting_values_in() -> None:
    values = {"order_id": 3002, "name": "O'Neil", "lines": [1, 2]}
    assert filled({"a": "$order_id", "b": ["$lines", "x$name"], "c": 1}, values) == {"a": 3002, "b": [[1, 2], "xO'Neil"], "c": 1}
    assert filled("$other costs $5", values) == "$other costs $5"
    assert filled("$order_id\u53f7", values) == "3002\u53f7"
    item = {"type": "function_call", "arguments": '{"id": "$order_id", "n": "$name"}', "id": "$order_id"}
    assert filled_item(item, values) == {"type": "function_call", "arguments": '{"id": 3002, "n": "O\'Neil"}', "id": "3002"}


def test_parameters_that_take_variables() -> None:
    schema = {
        "type": "object",
        "properties": {
            "n": {"type": "integer", "description": "how many"},
            "maybe": {"anyOf": [{"type": "number"}, {"type": "null"}]},
            "text": {"type": "string"},
            "kind": {"enum": ["a", "b"], "type": "string"},
            "rows": {"type": "array", "items": {"$ref": "#/$defs/Row"}},
        },
        "$defs": {"Row": {"type": "object", "properties": {"id": {"type": "integer"}}}},
    }
    made = accepting_variables(schema)["properties"]
    assert made["n"]["description"] == "how many" and [m["type"] for m in made["n"]["anyOf"]] == ["integer", "string"]
    assert [m["type"] for m in made["maybe"]["anyOf"]] == ["number", "null", "string"]
    assert made["text"] == {"type": "string"} and len(made["kind"]["anyOf"]) == 2
    assert "anyOf" in accepting_variables(schema)["$defs"]["Row"]["properties"]["id"]
