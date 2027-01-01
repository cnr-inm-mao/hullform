from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from hullform.model._utils import reject_unknown, require_mapping
from hullform.model.errors import HullFormError

CONVENTION_NAME = "hullform-rh-x-forward-y-port-z-up-v1"


@dataclass(frozen=True, slots=True)
class CoordinateSystemSpec:
    convention: str = CONVENTION_NAME
    length_unit: str = "m"
    angle_unit: str = "deg"
    origin: str = "assembly_midships_centerplane_baseline"

    def __post_init__(self) -> None:
        expected = {
            "convention": CONVENTION_NAME,
            "length_unit": "m",
            "angle_unit": "deg",
            "origin": "assembly_midships_centerplane_baseline",
        }
        actual = {
            "convention": self.convention,
            "length_unit": self.length_unit,
            "angle_unit": self.angle_unit,
            "origin": self.origin,
        }
        if actual != expected:
            raise HullFormError(
                "schema hullform-0.1 has a fixed coordinate system; "
                f"expected {expected}, got {actual}"
            )

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> CoordinateSystemSpec:
        if value is None:
            return cls()
        data = require_mapping(value, "coordinate_system")
        reject_unknown(
            data,
            {"convention", "length_unit", "angle_unit", "origin"},
            "coordinate_system",
        )
        return cls(**data)
