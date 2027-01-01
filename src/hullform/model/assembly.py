from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from hullform.model._utils import (
    reject_unknown,
    require_mapping,
    to_primitive,
)
from hullform.model.conventions import CoordinateSystemSpec
from hullform.model.enums import (
    Configuration,
    HullRole,
    HullSide,
    HullSlot,
    RelationKind,
)
from hullform.model.errors import HullFormError, RelationResolutionError
from hullform.model.hull import HullSpec
from hullform.model.instance import HullInstance
from hullform.model.transforms import HullTransform

SCHEMA_VERSION = "hullform-0.1"
CANONICAL_SLOTS = (HullSlot.HULL_0, HullSlot.HULL_1, HullSlot.HULL_2)


@dataclass(frozen=True, slots=True)
class ResolvedHull:
    id: str
    slot: HullSlot
    role: HullRole
    side: HullSide
    active: bool
    geometry: HullSpec
    transform: HullTransform
    relation_kind: RelationKind
    relation_source: str | None


@dataclass(frozen=True, slots=True)
class AssemblySpec:
    name: str
    configuration: Configuration
    hulls: tuple[HullInstance, ...]
    schema_version: str = SCHEMA_VERSION
    coordinate_system: CoordinateSystemSpec = field(
        default_factory=CoordinateSystemSpec
    )
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise HullFormError("assembly name cannot be empty")
        object.__setattr__(self, "configuration", Configuration(self.configuration))
        object.__setattr__(self, "hulls", tuple(self.hulls))
        object.__setattr__(self, "metadata", dict(self.metadata))
        if self.schema_version != SCHEMA_VERSION:
            raise HullFormError(
                f"unsupported schema_version {self.schema_version!r}; "
                f"expected {SCHEMA_VERSION!r}"
            )
        if not self.hulls:
            raise HullFormError("assembly must contain at least one hull instance")

        ids = [hull.id for hull in self.hulls]
        if len(ids) != len(set(ids)):
            raise HullFormError("hull instance IDs must be unique")
        slots = [hull.slot for hull in self.hulls]
        if len(slots) != len(set(slots)):
            raise HullFormError("hull slots must be unique")

        by_id = {hull.id: hull for hull in self.hulls}
        for hull in self.hulls:
            source = hull.relation.source
            if source is None:
                continue
            if source == hull.id:
                raise HullFormError(f"hull {hull.id!r} cannot reference itself")
            if source not in by_id:
                raise HullFormError(
                    f"hull {hull.id!r} references unknown source {source!r}"
                )

        self._validate_standard_configuration()
        self.resolve()  # also detects relation cycles

    def _validate_standard_configuration(self) -> None:
        expected: dict[Configuration, dict[HullSlot, tuple[HullRole, HullSide]]] = {
            Configuration.MONOHULL: {
                HullSlot.HULL_0: (HullRole.MAIN_HULL, HullSide.CENTER),
            },
            Configuration.CATAMARAN: {
                HullSlot.HULL_1: (HullRole.DEMIHULL, HullSide.PORT),
                HullSlot.HULL_2: (HullRole.DEMIHULL, HullSide.STARBOARD),
            },
            Configuration.TRIMARAN: {
                HullSlot.HULL_0: (HullRole.MAIN_HULL, HullSide.CENTER),
                HullSlot.HULL_1: (HullRole.AMA, HullSide.PORT),
                HullSlot.HULL_2: (HullRole.AMA, HullSide.STARBOARD),
            },
        }
        active = {hull.slot: hull for hull in self.hulls if hull.active}
        if set(active) != set(expected[self.configuration]):
            raise HullFormError(
                f"{self.configuration.value} requires active slots "
                f"{sorted(slot.value for slot in expected[self.configuration])}; "
                f"got {sorted(slot.value for slot in active)}"
            )
        for slot, (role, side) in expected[self.configuration].items():
            hull = active[slot]
            if hull.role is not role or hull.side is not side:
                raise HullFormError(
                    f"{slot.value} in {self.configuration.value} must be "
                    f"role={role.value}, side={side.value}"
                )

    def active_mask(self) -> tuple[int, int, int]:
        active_slots = {hull.slot for hull in self.hulls if hull.active}
        return tuple(int(slot in active_slots) for slot in CANONICAL_SLOTS)  # type: ignore[return-value]

    def relation_mask(self) -> tuple[str, str, str]:
        by_slot = {hull.slot: hull for hull in self.hulls if hull.active}
        return tuple(
            by_slot[slot].relation.kind.value if slot in by_slot else "absent"
            for slot in CANONICAL_SLOTS
        )  # type: ignore[return-value]

    def resolve(self) -> tuple[ResolvedHull, ...]:
        by_id = {hull.id: hull for hull in self.hulls}
        resolved_geometry: dict[str, HullSpec] = {}
        visiting: list[str] = []

        def geometry_for(hull_id: str) -> HullSpec:
            if hull_id in resolved_geometry:
                return resolved_geometry[hull_id]
            if hull_id in visiting:
                cycle = " -> ".join([*visiting, hull_id])
                raise RelationResolutionError(f"relation cycle detected: {cycle}")
            visiting.append(hull_id)
            hull = by_id[hull_id]
            kind = hull.relation.kind
            if kind is RelationKind.INDEPENDENT:
                if hull.geometry is None:
                    raise RelationResolutionError(
                        f"independent hull {hull.id!r} has no geometry"
                    )
                geometry = hull.geometry
            else:
                source = hull.relation.source
                if source is None:
                    raise RelationResolutionError(
                        f"related hull {hull.id!r} has no source"
                    )
                geometry = geometry_for(source)
                geometry = geometry.mirrored()
            visiting.pop()
            resolved_geometry[hull_id] = geometry
            return geometry

        result = []
        for hull in self.hulls:
            result.append(
                ResolvedHull(
                    id=hull.id,
                    slot=hull.slot,
                    role=hull.role,
                    side=hull.side,
                    active=True,
                    geometry=geometry_for(hull.id),
                    transform=hull.transform,
                    relation_kind=hull.relation.kind,
                    relation_source=hull.relation.source,
                )
            )
        return tuple(result)

    def to_dict(self) -> dict[str, Any]:
        payload = cast(dict[str, Any], to_primitive(self))
        return {"assembly": payload}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> AssemblySpec:
        root = require_mapping(value, "document")
        reject_unknown(root, {"assembly"}, "document")
        if "assembly" not in root:
            raise HullFormError("top-level assembly mapping is required")
        data = require_mapping(root["assembly"], "assembly")
        reject_unknown(
            data,
            {
                "name",
                "schema_version",
                "configuration",
                "coordinate_system",
                "hulls",
                "metadata",
            },
            "assembly",
        )
        for required in ("name", "configuration", "hulls"):
            if required not in data:
                raise HullFormError(f"assembly.{required} is required")
        hull_values = data["hulls"]
        if not isinstance(hull_values, list):
            raise HullFormError("assembly.hulls must be a list")
        return cls(
            name=str(data["name"]),
            schema_version=str(data.get("schema_version", SCHEMA_VERSION)),
            configuration=Configuration(data["configuration"]),
            coordinate_system=CoordinateSystemSpec.from_dict(
                data.get("coordinate_system")
            ),
            hulls=tuple(HullInstance.from_dict(item) for item in hull_values),
            metadata=data.get("metadata", {}),
        )
