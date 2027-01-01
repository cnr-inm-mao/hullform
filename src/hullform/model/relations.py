from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from hullform.model._utils import reject_unknown, require_mapping, valid_identifier
from hullform.model.enums import RelationKind
from hullform.model.errors import HullFormError


@dataclass(frozen=True, slots=True)
class HullRelation:
    """An independent hull, or a mirror image of another hull named by ``source``."""

    kind: RelationKind = RelationKind.INDEPENDENT
    source: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", RelationKind(str(self.kind)))
        if self.kind is RelationKind.INDEPENDENT:
            if self.source is not None:
                raise HullFormError("independent relation cannot define a source")
            return
        if self.source is None:
            raise HullFormError(f"{self.kind.value} relation requires source")
        object.__setattr__(self, "source", valid_identifier(self.source, "relation.source"))

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | str | None) -> HullRelation:
        if value is None:
            return cls()
        if isinstance(value, str):
            return cls(kind=RelationKind(value))
        data = require_mapping(value, "relation")
        reject_unknown(data, {"kind", "source"}, "relation")
        return cls(**data)
