from __future__ import annotations

from pathlib import Path
from typing import Any, TextIO

import yaml

from hullform.io.schema import validate_document
from hullform.model.assembly import AssemblySpec
from hullform.model.errors import HullFormError

PathLike = str | Path


def _load_document(text: str) -> Any:
    try:
        data: Any = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise HullFormError(f"invalid YAML: {error}") from error
    if data is None:
        raise HullFormError("YAML document is empty")
    return data


def loads_assembly(text: str) -> AssemblySpec:
    return AssemblySpec.from_dict(_load_document(text))


def loads_validated_assembly(text: str) -> AssemblySpec:
    data = _load_document(text)
    validate_document(data)
    return AssemblySpec.from_dict(data)


def load_assembly(source: PathLike | TextIO) -> AssemblySpec:
    if isinstance(source, (str, Path)):
        path = Path(source)
        return loads_assembly(path.read_text(encoding="utf-8"))
    return loads_assembly(source.read())


def load_validated_assembly(source: PathLike | TextIO) -> AssemblySpec:
    if isinstance(source, (str, Path)):
        path = Path(source)
        return loads_validated_assembly(path.read_text(encoding="utf-8"))
    return loads_validated_assembly(source.read())


def dump_assembly(assembly: AssemblySpec) -> str:
    # An inherited/absent geometry is omitted in schema-facing YAML. Keep the
    # normalized model/manifest representation unchanged, including its nulls.
    document = assembly.to_dict()
    for hull in document["assembly"]["hulls"]:
        if hull["geometry"] is None:
            del hull["geometry"]
    return yaml.safe_dump(
        document,
        sort_keys=False,
        allow_unicode=True,
    )
