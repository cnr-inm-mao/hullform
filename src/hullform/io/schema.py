from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from hullform.model.errors import SchemaValidationError


def schema_text() -> str:
    return (
        files("hullform.schemas")
        .joinpath("hullform-0.1.schema.json")
        .read_text(encoding="utf-8")
    )


def write_schema(path: str | Path) -> Path:
    output = Path(path)
    output.write_text(schema_text(), encoding="utf-8")
    return output


def validate_document(document: Any) -> None:
    """Validate a decoded document against HullForm's packaged schema."""
    schema = json.loads(schema_text())
    errors = sorted(
        Draft202012Validator(schema).iter_errors(document),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if not errors:
        return
    error = errors[0]
    location = ".".join(str(part) for part in error.absolute_path) or "document"
    raise SchemaValidationError(
        f"schema validation failed at {location}: {error.message}"
    )
