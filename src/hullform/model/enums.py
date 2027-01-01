"""Enumerations of the input format (only the values HullForm builds)."""

from enum import Enum
from typing import cast


class StrEnum(str, Enum):
    def __str__(self) -> str:
        return cast(str, self.value)


class Configuration(StrEnum):
    MONOHULL = "monohull"
    CATAMARAN = "catamaran"
    TRIMARAN = "trimaran"


class HullSlot(StrEnum):
    HULL_0 = "hull_0"
    HULL_1 = "hull_1"
    HULL_2 = "hull_2"


class HullRole(StrEnum):
    MAIN_HULL = "main_hull"
    DEMIHULL = "demihull"
    AMA = "ama"


class HullSide(StrEnum):
    CENTER = "center"
    PORT = "port"
    STARBOARD = "starboard"


class RelationKind(StrEnum):
    INDEPENDENT = "independent"
    MIRRORED = "mirrored"


class SectionType(StrEnum):
    ROUND = "round"


class BowType(StrEnum):
    CONVENTIONAL = "conventional"


class SternType(StrEnum):
    TRANSOM = "transom"
