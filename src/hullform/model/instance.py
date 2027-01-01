from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from hullform.model._utils import reject_unknown, require_mapping, valid_identifier
from hullform.model.enums import HullRole, HullSide, HullSlot, RelationKind
from hullform.model.errors import HullFormError
from hullform.model.hull import HullSpec
from hullform.model.relations import HullRelation
from hullform.model.transforms import HullTransform


@dataclass(frozen=True, slots=True)
class HullInstance:
    id: str
    slot: HullSlot
    role: HullRole
    side: HullSide
    active: bool = True
    geometry: HullSpec | None = None
    transform: HullTransform = field(default_factory=HullTransform)
    relation: HullRelation = field(default_factory=HullRelation)

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", valid_identifier(self.id))
        object.__setattr__(self, "slot", HullSlot(self.slot))
        object.__setattr__(self, "role", HullRole(self.role))
        object.__setattr__(self, "side", HullSide(self.side))
        if self.active is not True:
            raise HullFormError(f"hull {self.id!r}: every hull must be active")
        if self.relation.kind is RelationKind.INDEPENDENT:
            if self.geometry is None:
                raise HullFormError(f"independent hull {self.id!r} requires geometry")
        elif self.geometry is not None:
            raise HullFormError(f"mirrored hull {self.id!r} must not define geometry")

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> HullInstance:
        data = require_mapping(value, "hull instance")
        reject_unknown(
            data,
            {
                "id",
                "slot",
                "role",
                "side",
                "active",
                "geometry",
                "transform",
                "relation",
            },
            "hull instance",
        )
        for required in ("id", "slot", "role", "side"):
            if required not in data:
                raise HullFormError(f"hull instance {required} is required")
        relation = HullRelation.from_dict(data.get("relation"))
        geometry_value = data.get("geometry")
        geometry = (
            HullSpec.from_dict(geometry_value) if geometry_value is not None else None
        )
        return cls(
            id=str(data["id"]),
            slot=HullSlot(data["slot"]),
            role=HullRole(data["role"]),
            side=HullSide(data["side"]),
            active=data.get("active", True),
            geometry=geometry,
            transform=HullTransform.from_dict(data.get("transform")),
            relation=relation,
        )
