"""Exact, safe serialisation of the material run state for durable workflow snapshots.

The agents' working state holds ``Decimal`` amounts, Pydantic ``FinancialValue`` records and dataclasses such as
``ReportModel``. JSON alone would turn the amounts into floats and the records into plain dicts. This codec tags
them and restores them exactly. Only classes defined in the ``creditguard`` package can be restored: a snapshot can
never instantiate an arbitrary class.
"""
from __future__ import annotations

import dataclasses
import importlib
import json
from decimal import Decimal

ALLOWED_PREFIX = "creditguard."


def _qual(obj) -> str:
    t = type(obj)
    return f"{t.__module__}:{t.__qualname__}"


def _enc(x):
    if isinstance(x, Decimal):
        return {"__t": "dec", "v": str(x)}
    if isinstance(x, tuple):
        return {"__t": "tuple", "v": [_enc(v) for v in x]}
    if isinstance(x, (set, frozenset)):
        return {"__t": "set", "v": sorted((_enc(v) for v in x), key=json.dumps)}
    if isinstance(x, dict):
        if all(isinstance(k, str) for k in x) and "__t" not in x:
            return {k: _enc(v) for k, v in x.items()}
        return {"__t": "map", "v": [[_enc(k), _enc(v)] for k, v in x.items()]}
    if isinstance(x, list):
        return [_enc(v) for v in x]
    if hasattr(x, "model_dump") and hasattr(type(x), "model_validate"):
        return {"__t": "pyd", "cls": _qual(x), "v": _enc(x.model_dump())}
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return {"__t": "dc", "cls": _qual(x),
                "v": {f.name: _enc(getattr(x, f.name)) for f in dataclasses.fields(x)}}
    if x is None or isinstance(x, (str, bool, int, float)):
        return x
    raise TypeError(f"cannot snapshot a {type(x).__name__}")


def _cls(name: str):
    mod, _, qual = name.partition(":")
    if not mod.startswith(ALLOWED_PREFIX):
        raise ValueError(f"refusing to restore {name}: only creditguard classes can be restored")
    obj = importlib.import_module(mod)
    for part in qual.split("."):
        obj = getattr(obj, part)
    return obj


def _dec(x):
    if isinstance(x, list):
        return [_dec(v) for v in x]
    if not isinstance(x, dict):
        return x
    t = x.get("__t")
    if t is None:
        return {k: _dec(v) for k, v in x.items()}
    if t == "dec":
        return Decimal(x["v"])
    if t == "tuple":
        return tuple(_dec(v) for v in x["v"])
    if t == "set":
        return {_dec(v) for v in x["v"]}
    if t == "map":
        return {_dec(k): _dec(v) for k, v in x["v"]}
    if t == "pyd":
        return _cls(x["cls"]).model_validate(_dec(x["v"]))
    if t == "dc":
        cls = _cls(x["cls"])
        vals = _dec(x["v"])
        init = {f.name for f in dataclasses.fields(cls) if f.init}
        obj = cls(**{k: v for k, v in vals.items() if k in init})
        for k, v in vals.items():
            if k not in init:
                object.__setattr__(obj, k, v)
        return obj
    raise ValueError(f"unknown snapshot tag {t!r}")


def dumps(obj) -> str:
    return json.dumps(_enc(obj), separators=(",", ":"))  # insertion order kept: restored dicts iterate identically


def loads(s: str):
    return _dec(json.loads(s))
