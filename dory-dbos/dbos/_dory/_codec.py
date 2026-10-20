"""Canonical encoding (design §3.4) and semantic projection (§7.2)."""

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
from typing import Any, Callable, Protocol

from ._errors import DoryError, Reason


class Codec(Protocol):
    """Type-preserving canonical bytes. Two values are equal iff their bytes are."""

    name: str

    def encode(self, value: Any) -> bytes: ...

    def decode(self, data: bytes) -> Any: ...

    def equal(self, a: bytes, b: bytes) -> bool: ...

    def digest(self, data: bytes) -> bytes: ...


_TAG = "$t"


class TaggedJsonCodec:
    """FAKE canonical codec: sorted-key JSON with type tags.

    Keeps apart the pairs the feasibility probe found colliding in portable
    JSON (Decimal/str, date/str, tuple/list, microsecond-different times, [S9]).
    The real codec still needs a reviewed byte format and float rules.
    """

    name = "dory-tagged-json/0"

    def encode(self, value: Any) -> bytes:
        return json.dumps(
            self._to_json(value),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

    def decode(self, data: bytes) -> Any:
        return self._from_json(json.loads(data))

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
            Reason.UNSUPPORTED, f"cannot canonically encode {type(v).__qualname__}"
        )

    def _from_json(self, v: Any) -> Any:
        if isinstance(v, list):
            return [self._from_json(x) for x in v]
        if not isinstance(v, dict):
            return v
        tag = v.get(_TAG)
        if tag is None:
            return {k: self._from_json(x) for k, x in v.items()}
        raw = v["v"]
        if tag == "dict":
            return {k: self._from_json(x) for k, x in raw.items()}
        if tag == "tuple":
            return tuple(self._from_json(x) for x in raw)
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
    """Keeps only the fields that affect a step's result (§7.2).

    FAKE: generic rules only (SQLAlchemy rows, dataclasses, pydantic models,
    mappings). The per-SDK rules of §7.2 for messages, model configuration and
    tool definitions are not written yet; register them with `register`.
    """

    def __init__(self) -> None:
        self._rules: list[tuple[type, Callable[[Any], Any]]] = []

    def register(self, typ: type, rule: Callable[[Any], Any]) -> None:
        """Rules run before the generic ones; later registrations win."""
        self._rules.insert(0, (typ, rule))

    def project(self, v: Any) -> Any:
        for typ, rule in self._rules:
            if isinstance(v, typ):
                return self.project(rule(v))
        if v is None or isinstance(v, (bool, int, float, str, bytes)):
            return v
        if hasattr(v, "_sa_instance_state"):
            # ORM entities must not leave a transaction (Appendix A.3).
            raise DoryError(Reason.UNSUPPORTED, "ORM entity crossed a step boundary")
        if hasattr(v, "_asdict") and hasattr(v, "_mapping"):  # sqlalchemy Row
            return {k: self.project(x) for k, x in v._asdict().items()}
        if dataclasses.is_dataclass(v) and not isinstance(v, type):
            return {
                f.name: self.project(getattr(v, f.name)) for f in dataclasses.fields(v)
            }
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


class Canonicalizer:
    """Projection + codec + size limits: what every step input and result
    passes through before it is logged, compared or recorded."""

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

    def input_bytes(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> bytes:
        data = self.codec.encode(
            self.projector.project({"args": list(args), "kwargs": kwargs})
        )
        if len(data) > self._max_input:
            raise DoryError(Reason.SIZE_LIMIT, f"input of {len(data)} bytes")
        return data

    def result_bytes(self, value: Any) -> bytes:
        data = self.codec.encode(self.projector.project(value))
        if len(data) > self._max_result:
            raise DoryError(Reason.SIZE_LIMIT, f"result of {len(data)} bytes")
        return data

    def decode(self, data: bytes) -> Any:
        return self.codec.decode(data)

    def digest(self, data: bytes) -> bytes:
        return self.codec.digest(data)
