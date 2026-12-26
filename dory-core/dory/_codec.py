"""Canonical encoding of what calls get and return, and what of an object counts
(projection)."""

from __future__ import annotations

import base64
import dataclasses
import datetime as dt
import decimal
import hashlib
import json
import math
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Callable, Optional, Protocol

from ._errors import DoryError, Reason

# Rebuilds an object from the projected value of a Tagged kind.
Reviver = Callable[[str, Any], Any]


@dataclass(frozen=True)
class Tagged:
    """A projected value that keeps its kind, such as "langchain.message".
    The codec encodes the kind with the value, so that decode can hand the
    workflow function an object of that kind again, built from the
    projected fields only."""

    kind: str
    value: Any


class Codec(Protocol):
    """Type-preserving canonical bytes. Two values are equal iff their bytes are."""

    name: str

    def encode(self, value: Any) -> bytes: ...

    def decode(self, data: bytes, revive: Optional[Reviver] = None) -> Any: ...

    def equal(self, a: bytes, b: bytes) -> bool: ...

    def digest(self, data: bytes) -> bytes: ...


_TAG = "$t"
_dumps = json.JSONEncoder(
    sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
).encode


class TaggedJsonCodec:
    """FAKE canonical codec: sorted-key JSON with type tags.

    Keeps apart the pairs the feasibility probe found colliding in portable
    JSON (Decimal/str, date/str, tuple/list, microsecond-different times, [S9]).
    The real codec still needs a reviewed byte format and float rules.
    """

    name = "dory-tagged-json/0"

    def encode(self, value: Any) -> bytes:
        return _dumps(self._to_json(value)).encode("utf-8")

    def decode(self, data: bytes, revive: Optional[Reviver] = None) -> Any:
        return self._from_json(json.loads(data), revive)

    def equal(self, a: bytes, b: bytes) -> bool:
        return a == b

    def digest(self, data: bytes) -> bytes:
        return hashlib.sha256(data).digest()

    def _to_json(self, v: Any) -> Any:
        if v is None or isinstance(v, (bool, str)):
            return v
        if isinstance(v, int):
            return v
        if isinstance(v, float):
            if not math.isfinite(v):
                raise DoryError(Reason.UNSUPPORTED, "non-finite float")
            return v
        if isinstance(v, decimal.Decimal):
            return {_TAG: "decimal", "v": str(v)}
        if isinstance(v, dt.datetime):  # before date: datetime is a date
            return {_TAG: "datetime", "v": v.isoformat()}
        if isinstance(v, dt.date):
            return {_TAG: "date", "v": v.isoformat()}
        if isinstance(v, dt.time):
            return {_TAG: "time", "v": v.isoformat()}
        if isinstance(v, (bytes, bytearray)):
            return {_TAG: "bytes", "v": base64.b64encode(bytes(v)).decode("ascii")}
        if isinstance(v, uuid.UUID):
            return {_TAG: "uuid", "v": str(v)}
        if isinstance(v, Tagged):
            return {_TAG: "obj", "k": v.kind, "v": self._to_json(v.value)}
        if isinstance(v, tuple):
            return {_TAG: "tuple", "v": [self._to_json(x) for x in v]}
        if isinstance(v, list):
            return [self._to_json(x) for x in v]
        if isinstance(v, dict):
            if not all(isinstance(k, str) for k in v):
                raise DoryError(Reason.UNSUPPORTED, "object keys must be strings")
            body = {k: self._to_json(x) for k, x in v.items()}
            return {_TAG: "dict", "v": body} if _TAG in v else body
        raise DoryError(
            Reason.UNSUPPORTED,
            f"cannot canonically encode {type(v).__qualname__}"
            " (dory.register_projection says what of such an object counts)",
        )

    def _from_json(self, v: Any, revive: Optional[Reviver]) -> Any:
        if isinstance(v, list):
            return [self._from_json(x, revive) for x in v]
        if not isinstance(v, dict):
            return v
        tag = v.get(_TAG)
        if tag is None:
            return {k: self._from_json(x, revive) for k, x in v.items()}
        raw = v["v"]
        if tag == "dict":
            return {k: self._from_json(x, revive) for k, x in raw.items()}
        if tag == "tuple":
            return tuple(self._from_json(x, revive) for x in raw)
        if tag == "obj":
            value = self._from_json(raw, revive)
            return revive(v["k"], value) if revive is not None else value
        if tag == "decimal":
            return decimal.Decimal(raw)
        if tag == "datetime":
            return dt.datetime.fromisoformat(raw)
        if tag == "date":
            return dt.date.fromisoformat(raw)
        if tag == "time":
            return dt.time.fromisoformat(raw)
        if tag == "bytes":
            return base64.b64decode(raw)
        if tag == "uuid":
            return uuid.UUID(raw)
        raise ValueError(f"unknown tag {tag!r}")


class Projector:
    """Keeps only the fields that a call's result depends on.

    Generic rules: SQLAlchemy rows, dataclasses, pydantic models (an
    instance by its fields, a class by its JSON schema), mappings and
    sequences. Applications and adapters add rules with `register`; those
    for LangChain's objects are in langchain.py, for whoever uses them.
    """

    def __init__(self) -> None:
        self._rules: list[tuple[type, Callable[[Any], Any]]] = []
        self.plain_containers = True  # no rule applies to a dict or a list
        self._revivers: dict[str, Callable[[Any], Any]] = {}

    def register(self, typ: type, rule: Callable[[Any], Any]) -> None:
        """Rules run before the generic ones; later registrations win.
        A rule may return a Tagged value; see register_reviver."""
        self._rules.insert(0, (typ, rule))
        if issubclass(dict, typ) or issubclass(list, typ):
            self.plain_containers = False

    def register_reviver(self, kind: str, revive: Callable[[Any], Any]) -> None:
        """How decode rebuilds an object from a Tagged value of this kind."""
        self._revivers[kind] = revive

    def revive(self, kind: str, value: Any) -> Any:
        reviver = self._revivers.get(kind)
        return reviver(value) if reviver is not None else value

    def project(self, v: Any) -> Any:
        if v is None or isinstance(v, (bool, int, float, str, bytes)):
            return v
        for typ, rule in self._rules:
            if isinstance(v, typ):
                out = rule(v)
                if isinstance(out, Tagged):
                    return Tagged(out.kind, self.project(out.value))
                return self.project(out)
        if isinstance(v, Tagged):
            return Tagged(v.kind, self.project(v.value))
        if hasattr(v, "_sa_instance_state"):
            # ORM entities must not leave a transaction.
            raise DoryError(Reason.UNSUPPORTED, "an ORM entity in a call's input or result")
        if hasattr(v, "_asdict") and hasattr(v, "_mapping"):  # sqlalchemy Row
            return {k: self.project(x) for k, x in v._asdict().items()}
        if dataclasses.is_dataclass(v) and not isinstance(v, type):
            return {
                f.name: self.project(getattr(v, f.name)) for f in dataclasses.fields(v)
            }
        if isinstance(v, type) and hasattr(v, "model_json_schema"):
            # A pydantic model class, such as a structured output schema.
            return {"pydantic_schema": self.project(v.model_json_schema())}
        if hasattr(v, "model_dump"):  # pydantic v2
            return self.project(v.model_dump(mode="python"))
        if isinstance(v, Mapping):
            return {k: self.project(x) for k, x in v.items()}
        if isinstance(v, tuple):
            return tuple(self.project(x) for x in v)
        if isinstance(v, list):
            return [self.project(x) for x in v]
        if isinstance(v, (set, frozenset)):
            raise DoryError(Reason.UNSUPPORTED, "unordered collections are not canonical")
        return v  # leaf types the codec knows (Decimal, datetime, UUID, ...)


_PLAIN = frozenset({str, int, bool, type(None)})


def _is_json(v: Any) -> bool:
    """Whether v consists of JSON values of exactly Python's own types, which
    projection and TaggedJsonCodec's tags leave as they are."""
    t = type(v)
    if t in _PLAIN:
        return True
    if t is dict:
        for k, x in v.items():
            if type(k) is not str or k == _TAG or (type(x) not in _PLAIN and not _is_json(x)):
                return False
        return True
    if t is list:
        for x in v:
            if type(x) not in _PLAIN and not _is_json(x):
                return False
        return True
    return t is float and math.isfinite(v)


# The rules of this process, for every Dory in it (dory.register_projection).
projector = Projector()


class Canonicalizer:
    """Projection + codec + size limits: what every call's input and result
    passes through before it is compared or recorded."""

    def __init__(
        self,
        codec: Codec,
        projector: Projector,
        *,
        max_input_bytes: int,
        max_result_bytes: int,
    ) -> None:
        self.codec = codec
        self.projector = projector
        self._max_input = max_input_bytes
        self._max_result = max_result_bytes

    def _encode(self, value: Any) -> bytes:
        if (
            type(self.codec) is TaggedJsonCodec
            and self.projector.plain_containers
            and _is_json(value)
        ):
            # Most of what is encoded is a request to a model: plain JSON, long,
            # and encoded again in V. The bytes are the same, without the copies.
            return _dumps(value).encode("utf-8")
        return self.codec.encode(self.projector.project(value))

    def input_bytes(self, value: Any) -> bytes:
        data = self._encode(value)
        if len(data) > self._max_input:
            raise DoryError(Reason.SIZE_LIMIT, f"input of {len(data)} bytes")
        return data

    def result_bytes(self, value: Any) -> bytes:
        data = self._encode(value)
        if len(data) > self._max_result:
            raise DoryError(Reason.SIZE_LIMIT, f"result of {len(data)} bytes")
        return data

    def decode(self, data: bytes) -> Any:
        """A new copy of the value, with Tagged values rebuilt as objects."""
        return self.codec.decode(data, self.projector.revive)

    def digest(self, data: bytes) -> bytes:
        return self.codec.digest(data)
