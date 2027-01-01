from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any, cast

from hullform.model._utils import (
    finite_float,
    fixed,
    positive_float,
    ratio,
    reject_unknown,
    require_mapping,
    to_primitive,
)
from hullform.model.enums import BowType, SectionType, SternType
from hullform.model.errors import HullFormError
from hullform.model.terminal_design import DisplacementTerminalSpec


@dataclass(frozen=True, slots=True)
class PrincipalDimensions:
    length: float
    beam: float
    depth: float
    design_draft: float = 0.0
    baseline_z: float = 0.0
    longitudinal_origin: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "length", positive_float(self.length, "length"))
        object.__setattr__(self, "beam", positive_float(self.beam, "beam"))
        object.__setattr__(self, "depth", positive_float(self.depth, "depth"))
        draft = positive_float(self.design_draft, "design_draft")
        if draft >= self.depth:
            raise HullFormError("design_draft must be below depth")
        object.__setattr__(self, "design_draft", draft)
        object.__setattr__(self, "baseline_z", fixed(self.baseline_z, 0.0, "baseline_z"))
        object.__setattr__(
            self,
            "longitudinal_origin",
            fixed(self.longitudinal_origin, 0.0, "longitudinal_origin"),
        )

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> PrincipalDimensions:
        data = require_mapping(value, "principal_dimensions")
        reject_unknown(
            data,
            {
                "length",
                "beam",
                "depth",
                "design_draft",
                "baseline_z",
                "longitudinal_origin",
            },
            "principal_dimensions",
        )
        for required in ("length", "beam", "depth", "design_draft"):
            if required not in data:
                raise HullFormError(f"principal_dimensions.{required} is required")
        return cls(**data)


@dataclass(frozen=True, slots=True)
class LongitudinalShapeSpec:
    fullness: float = 0.65
    bow_fullness: float | None = None
    stern_fullness: float | None = None
    parallel_midbody_ratio: float = 0.0
    station_distribution: str = "cosine"

    def __post_init__(self) -> None:
        object.__setattr__(self, "fullness", positive_float(self.fullness, "fullness"))
        for name in ("bow_fullness", "stern_fullness"):
            fixed(getattr(self, name), None, "longitudinal_shape." + name)
        object.__setattr__(
            self,
            "parallel_midbody_ratio",
            fixed(self.parallel_midbody_ratio, 0.0, "parallel_midbody_ratio"),
        )
        fixed(self.station_distribution, "cosine", "station_distribution")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> LongitudinalShapeSpec:
        if value is None:
            return cls()
        data = require_mapping(value, "longitudinal_shape")
        reject_unknown(
            data,
            {
                "fullness",
                "bow_fullness",
                "stern_fullness",
                "parallel_midbody_ratio",
                "station_distribution",
            },
            "longitudinal_shape",
        )
        return cls(**data)


@dataclass(frozen=True, slots=True)
class SectionSideSpec:
    fullness: float = 2.2
    deadrise_angle: float = 0.0
    flare_angle: float = 0.0
    tumblehome_ratio: float = 0.0
    deck_half_breadth_ratio: float = 1.0
    roundness: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "fullness", positive_float(self.fullness, "fullness"))
        for name in ("deadrise_angle", "flare_angle"):
            object.__setattr__(self, name, finite_float(getattr(self, name), name))
        for name, value in (
            ("tumblehome_ratio", 0.0),
            ("deck_half_breadth_ratio", 1.0),
            ("roundness", 1.0),
        ):
            object.__setattr__(self, name, fixed(getattr(self, name), value, name))

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> SectionSideSpec:
        if value is None:
            return cls()
        data = require_mapping(value, "section side")
        reject_unknown(
            data,
            {
                "fullness",
                "deadrise_angle",
                "flare_angle",
                "tumblehome_ratio",
                "deck_half_breadth_ratio",
                "roundness",
            },
            "section side",
        )
        return cls(**data)


@dataclass(frozen=True, slots=True)
class SectionFamilySpec:
    type: SectionType = SectionType.ROUND
    port: SectionSideSpec = SectionSideSpec()
    starboard: SectionSideSpec = SectionSideSpec()
    chine_type: str = "none"

    def __post_init__(self) -> None:
        object.__setattr__(self, "type", SectionType(self.type))
        fixed(self.chine_type, "none", "section.chine_type")

    def mirrored(self) -> SectionFamilySpec:
        return replace(self, port=self.starboard, starboard=self.port)

    @property
    def is_symmetric(self) -> bool:
        return self.port == self.starboard

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> SectionFamilySpec:
        if value is None:
            return cls()
        data = dict(require_mapping(value, "section"))
        reject_unknown(
            data,
            {"type", "port", "starboard", "symmetric", "chine_type"},
            "section",
        )
        symmetric = data.pop("symmetric", None)
        if symmetric is not None and ("port" in data or "starboard" in data):
            raise HullFormError("section.symmetric cannot be mixed with port/starboard")
        if symmetric is not None:
            side = SectionSideSpec.from_dict(symmetric)
            port = side
            starboard = side
        else:
            port = SectionSideSpec.from_dict(data.pop("port", None))
            starboard = SectionSideSpec.from_dict(data.pop("starboard", None))
        return cls(port=port, starboard=starboard, **data)


@dataclass(frozen=True, slots=True)
class BowSpec:
    type: BowType = BowType.CONVENTIONAL
    length_ratio: float = 0.20
    fullness: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "type", BowType(self.type))
        object.__setattr__(
            self, "length_ratio", ratio(self.length_ratio, "bow.length_ratio")
        )
        object.__setattr__(
            self, "fullness", positive_float(self.fullness, "bow.fullness")
        )

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> BowSpec:
        if value is None:
            return cls()
        data = require_mapping(value, "bow")
        reject_unknown(data, {"type", "length_ratio", "fullness"}, "bow")
        return cls(**data)


@dataclass(frozen=True, slots=True)
class SternSpec:
    type: SternType = SternType.TRANSOM
    length_ratio: float = 0.20
    fullness: float = 1.0
    transom_width_ratio: float = 0.75
    transom_draft_ratio: float = 0.0
    transom_rake_angle: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "type", SternType(self.type))
        object.__setattr__(
            self, "length_ratio", ratio(self.length_ratio, "stern.length_ratio")
        )
        object.__setattr__(
            self, "fullness", positive_float(self.fullness, "stern.fullness")
        )
        object.__setattr__(
            self,
            "transom_width_ratio",
            ratio(self.transom_width_ratio, "stern.transom_width_ratio"),
        )
        for name in ("transom_draft_ratio", "transom_rake_angle"):
            object.__setattr__(self, name, fixed(getattr(self, name), 0.0, "stern." + name))
        if self.transom_width_ratio <= 0.0:
            raise HullFormError("stern.transom_width_ratio must be positive")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> SternSpec:
        if value is None:
            return cls()
        data = require_mapping(value, "stern")
        reject_unknown(
            data,
            {
                "type",
                "length_ratio",
                "fullness",
                "transom_width_ratio",
                "transom_draft_ratio",
                "transom_rake_angle",
            },
            "stern",
        )
        return cls(**data)


@dataclass(frozen=True, slots=True)
class BulbSpec:
    enabled: bool = False
    length: float = 0.0
    maximum_width: float = 0.0
    maximum_height: float = 0.0
    center_x: float = 0.0
    center_z: float = 0.0
    fullness: float = 1.0

    def __post_init__(self) -> None:
        # No bulb is built in this release; the block keeps its neutral values.
        fixed(self.enabled, False, "bulb.enabled")
        for name in ("length", "maximum_width", "maximum_height", "center_x", "center_z"):
            object.__setattr__(self, name, fixed(getattr(self, name), 0.0, "bulb." + name))
        object.__setattr__(self, "fullness", fixed(self.fullness, 1.0, "bulb.fullness"))

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> BulbSpec:
        if value is None:
            return cls()
        data = require_mapping(value, "bulb")
        reject_unknown(
            data,
            {
                "enabled",
                "length",
                "maximum_width",
                "maximum_height",
                "center_x",
                "center_z",
                "fullness",
            },
            "bulb",
        )
        return cls(**data)


@dataclass(frozen=True, slots=True)
class DiscretizationSpec:
    number_of_stations: int = 19
    section_points_per_side: int = 30

    def __post_init__(self) -> None:
        fixed(self.number_of_stations, 19, "discretization.number_of_stations")
        fixed(self.section_points_per_side, 30, "discretization.section_points_per_side")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> DiscretizationSpec:
        if value is None:
            return cls()
        data = require_mapping(value, "discretization")
        reject_unknown(
            data,
            {"number_of_stations", "section_points_per_side"},
            "discretization",
        )
        return cls(**data)


@dataclass(frozen=True, slots=True)
class HullSpec:
    principal_dimensions: PrincipalDimensions
    longitudinal_shape: LongitudinalShapeSpec = LongitudinalShapeSpec()
    section: SectionFamilySpec = SectionFamilySpec()
    bow: BowSpec = BowSpec()
    stern: SternSpec = SternSpec()
    bulb: BulbSpec = BulbSpec()
    discretization: DiscretizationSpec = DiscretizationSpec()
    terminal_design: DisplacementTerminalSpec | None = None

    def __post_init__(self) -> None:
        if self.bow.length_ratio + self.stern.length_ratio > 1.0:
            raise HullFormError("bow and stern length ratios cannot sum above 1")
        self._validate_terminal_design()

    def _validate_terminal_design(self) -> None:
        terminal = self.terminal_design
        if not isinstance(terminal, DisplacementTerminalSpec):
            raise HullFormError("geometry.terminal_design is required")
        dimensions = self.principal_dimensions
        if terminal.forefoot.run_m >= self.bow.length_ratio * dimensions.length:
            raise HullFormError("forefoot.run_m must be shorter than the bow region")
        if terminal.forefoot.rise_m >= dimensions.depth:
            raise HullFormError("forefoot.rise_m must be below the local deck")

    def mirrored(self) -> HullSpec:
        """Mirror local side semantics without changing principal dimensions."""
        return replace(self, section=self.section.mirrored())

    def to_dict(self) -> dict[str, Any]:
        return cast(dict[str, Any], to_primitive(self))

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> HullSpec:
        data = require_mapping(value, "geometry")
        reject_unknown(
            data,
            {
                "principal_dimensions",
                "longitudinal_shape",
                "section",
                "bow",
                "stern",
                "bulb",
                "discretization",
                "terminal_design",
            },
            "geometry",
        )
        for required in ("principal_dimensions", "terminal_design"):
            if required not in data:
                raise HullFormError(f"geometry.{required} is required")
        return cls(
            principal_dimensions=PrincipalDimensions.from_dict(
                data["principal_dimensions"]
            ),
            longitudinal_shape=LongitudinalShapeSpec.from_dict(
                data.get("longitudinal_shape")
            ),
            section=SectionFamilySpec.from_dict(data.get("section")),
            bow=BowSpec.from_dict(data.get("bow")),
            stern=SternSpec.from_dict(data.get("stern")),
            bulb=BulbSpec.from_dict(data.get("bulb")),
            discretization=DiscretizationSpec.from_dict(data.get("discretization")),
            terminal_design=DisplacementTerminalSpec.from_dict(data["terminal_design"]),
        )
