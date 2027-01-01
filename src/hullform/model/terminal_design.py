"""Terminal design intent: geometry family, rounded forefoot, planar transom and deck."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from hullform.model._utils import positive_float, reject_unknown, require_mapping
from hullform.model.errors import HullFormError

DisplacementFamily = Literal[
    "round_bilge_monohull_v1",
    "round_bilge_multihull_v2",
    "round_bilge_monohull_v2",
    "round_bilge_multihull_v4",
]
# Reference family (monohull v1, multihull v2) and monotone-transom family
# (monohull v2, multihull v4).
DISPLACEMENT_FAMILIES = (
    "round_bilge_monohull_v1",
    "round_bilge_multihull_v2",
    "round_bilge_monohull_v2",
    "round_bilge_multihull_v4",
)


def _positive_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise HullFormError(f"{name} must be a finite positive number")
    return positive_float(value, name)


def _component(value: Any, names: set[str], context: str) -> Mapping[str, Any]:
    data = require_mapping(value, context)
    reject_unknown(data, names, context)
    missing = names - set(data)
    if missing:
        raise HullFormError(f"{context} requires {', '.join(sorted(missing))}")
    return data


@dataclass(frozen=True, slots=True)
class RoundedForefootSpec:
    """Longitudinal run and vertical rise of the bow's rounded forefoot, metres."""

    run_m: float
    rise_m: float
    type: Literal["rounded_forefoot_v1"] = "rounded_forefoot_v1"

    def __post_init__(self) -> None:
        if self.type != "rounded_forefoot_v1":
            raise HullFormError("unsupported forefoot type")
        for name in ("run_m", "rise_m"):
            object.__setattr__(
                self, name, _positive_number(getattr(self, name), f"forefoot.{name}")
            )

    @classmethod
    def from_dict(cls, value: Any) -> RoundedForefootSpec:
        return cls(**_component(value, {"type", "run_m", "rise_m"}, "forefoot"))


@dataclass(frozen=True, slots=True)
class PlanarTransomSectionSpec:
    """Complete superelliptic half-perimeter; breadth is owned by SternSpec."""

    exponent: float
    type: Literal["planar_superellipse_v1"] = "planar_superellipse_v1"

    def __post_init__(self) -> None:
        if self.type != "planar_superellipse_v1":
            raise HullFormError("unsupported transom section type")
        exponent = _positive_number(self.exponent, "transom_section.exponent")
        if exponent < 2.0:
            raise HullFormError("transom_section.exponent must be >= 2")
        object.__setattr__(self, "exponent", exponent)

    @classmethod
    def from_dict(cls, value: Any) -> PlanarTransomSectionSpec:
        return cls(**_component(value, {"type", "exponent"}, "transom_section"))


@dataclass(frozen=True, slots=True)
class FlatDeckSpec:
    """Separate horizontal local closure at baseline_z + depth; no bridgedeck."""

    type: Literal["horizontal_closure_v1"] = "horizontal_closure_v1"

    def __post_init__(self) -> None:
        if self.type != "horizontal_closure_v1":
            raise HullFormError("unsupported local deck type")

    @classmethod
    def from_dict(cls, value: Any) -> FlatDeckSpec:
        return cls(**_component(value, {"type"}, "deck"))


@dataclass(frozen=True, slots=True)
class DisplacementTerminalSpec:
    """Versioned family intent composed with the existing HullSpec descriptors."""

    family: DisplacementFamily
    forefoot: RoundedForefootSpec
    transom_section: PlanarTransomSectionSpec
    deck: FlatDeckSpec

    def __post_init__(self) -> None:
        if self.family not in DISPLACEMENT_FAMILIES:
            raise HullFormError(
                f"unsupported geometry family {self.family!r}; expected one of {DISPLACEMENT_FAMILIES}"
            )
        for name, expected in (
            ("forefoot", RoundedForefootSpec),
            ("transom_section", PlanarTransomSectionSpec),
            ("deck", FlatDeckSpec),
        ):
            if not isinstance(getattr(self, name), expected):
                raise HullFormError(
                    f"terminal_design.{name} requires {expected.__name__}"
                )

    @classmethod
    def from_dict(cls, value: Any) -> DisplacementTerminalSpec:
        data = _component(
            value, {"family", "forefoot", "transom_section", "deck"}, "terminal_design"
        )
        return cls(
            family=data["family"],
            forefoot=RoundedForefootSpec.from_dict(data["forefoot"]),
            transom_section=PlanarTransomSectionSpec.from_dict(data["transom_section"]),
            deck=FlatDeckSpec.from_dict(data["deck"]),
        )
