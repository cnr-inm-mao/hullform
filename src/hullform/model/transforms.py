from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from hullform.model._utils import finite_float, fixed, reject_unknown, require_mapping


@dataclass(frozen=True, slots=True)
class HullTransform:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    mirror_y: bool = False

    def __post_init__(self) -> None:
        for name in ("x", "y", "z"):
            object.__setattr__(self, name, finite_float(getattr(self, name), name))
        # Placements are translations only; the hull mirror is a relation.
        for name in ("yaw", "pitch", "roll"):
            object.__setattr__(self, name, fixed(getattr(self, name), 0.0, "transform." + name))
        fixed(self.mirror_y, False, "transform.mirror_y")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> HullTransform:
        if value is None:
            return cls()
        data = require_mapping(value, "transform")
        reject_unknown(
            data,
            {"x", "y", "z", "yaw", "pitch", "roll", "mirror_y"},
            "transform",
        )
        return cls(**data)
