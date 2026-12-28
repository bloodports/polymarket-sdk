"""Inspect public models using the pinned Python package with all extras installed."""
import dataclasses
import json
from pathlib import Path
import sys
import typing

import polymarket
from pydantic import BaseModel

root = Path(sys.argv[1]).resolve() / "src"
if not Path(polymarket.__file__).resolve().is_relative_to(root):
    raise SystemExit("Python package is not loaded from the chosen upstream checkout")


def record(cls):
    if isinstance(cls, type) and issubclass(cls, BaseModel):
        names = list(cls.model_fields) + list(cls.model_computed_fields)
        kind = "model"
    elif dataclasses.is_dataclass(cls):
        names = [f.name for f in dataclasses.fields(cls)]
        kind = "dataclass"
        if not isinstance(cls, type):
            cls = type(cls)
            kind = "constant"
    elif typing.is_typeddict(cls):
        names = list(cls.__annotations__)
        kind = "TypedDict"
    else:
        return None
    props = {
        name for base in cls.__mro__ if base.__module__.startswith("polymarket.")
        for name, value in vars(base).items() if isinstance(value, property)
    }
    public = sorted(x for x in set(names) | props if not x.startswith("_"))
    return {"kind": kind, "fields": public}


out = {}
for name in polymarket.__all__:
    entry = record(getattr(polymarket, name))
    if entry is not None:
        out[name] = entry
print(json.dumps(out, sort_keys=True))
