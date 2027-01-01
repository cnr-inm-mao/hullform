from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Any

from hullform.model.errors import HullFormError

_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]*$")


def require_mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise HullFormError(f"{name} must be a mapping")
    return value


def finite_float(value: Any, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise HullFormError(f"{name} must be a finite number") from error
    if not math.isfinite(result):
        raise HullFormError(f"{name} must be a finite number")
    return result


def positive_float(value: Any, name: str) -> float:
    result = finite_float(value, name)
    if result <= 0.0:
        raise HullFormError(f"{name} must be greater than zero")
    return result


def ratio(value: Any, name: str, *, inclusive: bool = True) -> float:
    result = finite_float(value, name)
    lower_ok = result >= 0.0 if inclusive else result > 0.0
    upper_ok = result <= 1.0 if inclusive else result < 1.0
    if not (lower_ok and upper_ok):
        brackets = "[0, 1]" if inclusive else "(0, 1)"
        raise HullFormError(f"{name} must be in {brackets}")
    return result


def valid_identifier(value: Any, name: str = "id") -> str:
    text = str(value)
    if not _ID_PATTERN.fullmatch(text):
        raise HullFormError(f"{name} must match {_ID_PATTERN.pattern!r}; got {text!r}")
    return text


def reject_unknown(data: Mapping[str, Any], allowed: set[str], context: str) -> None:
    unknown = set(data) - allowed
    if unknown:
        names = ", ".join(sorted(unknown))
        raise HullFormError(f"unknown {context} field(s): {names}")


def to_primitive(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {
            field.name: to_primitive(getattr(value, field.name))
            for field in fields(value)
            if not (
                field.metadata.get("omit_when_none")
                and getattr(value, field.name) is None
            )
        }
    if isinstance(value, Mapping):
        return {str(key): to_primitive(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [to_primitive(item) for item in value]
    return value


def fixed(value: Any, expected: Any, name: str) -> Any:
    """Require a field that has a single supported value in this release."""
    if type(value) is bool or type(expected) is bool or value is None or expected is None:
        same = value is expected
    else:
        same = isinstance(value, int | float | str) and value == expected
    if not same:
        raise HullFormError(f"{name} must be {expected!r} (fixed in HullForm 1.0); got {value!r}")
    return expected
