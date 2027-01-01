"""Sequential design batches: one template, up to 256 explicit design vectors.

This is build orchestration, not sampling or optimization. Each row keeps its
complete decoded input and runs the ordinary build.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import yaml

from hullform import __version__
from hullform.artifacts.manifest import utc_now
from hullform.geometry.design_space import (
    REFERENCE_SPACE,
    apply_assembly_vector,
    assembly_design_space,
)
from hullform.geometry.ocp_family import SPACE_V4
from hullform.io.yaml import (
    dump_assembly,
    load_validated_assembly,
    loads_validated_assembly,
)
from hullform.model._utils import to_primitive
from hullform.model.assembly import AssemblySpec
from hullform.model.errors import HullFormError
from hullform.workflow.build import Progress, build, validate_capabilities

BATCH_VERSION = "hullform-batch-0.1"
MAX_SAMPLES = 256


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _digest(value: Any) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _save(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(_json(value), encoding="utf-8")
    temporary.replace(path)


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _descriptor(template: AssemblySpec, version: str) -> dict[str, Any]:
    if version not in (REFERENCE_SPACE, SPACE_V4):
        raise ValueError(
            f"design_space_version must be {REFERENCE_SPACE} or {SPACE_V4}"
        )
    validate_capabilities(template)
    descriptor = assembly_design_space(template)
    if descriptor["design_space_version"] != version:
        raise ValueError("geometry family and design-space version mismatch")
    return {
        **descriptor,
        "assembly_template": template.to_dict(),
        "coordinate_scope": "local_hulls_and_assembly_placement",
    }


def _decode(
    template: AssemblySpec, descriptor: dict[str, Any], sample: Any
) -> tuple[AssemblySpec, list[float]]:
    parameters = descriptor["parameters"]
    if not isinstance(sample, list) or len(sample) != len(parameters):
        raise ValueError("sample must be a list with the declared vector dimension")
    if any(
        isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v)
        for v in sample
    ):
        raise ValueError("sample coordinates must be finite numbers, not booleans")
    vector = [float(v) if v != 0 else 0.0 for v in sample]
    result = apply_assembly_vector(template, vector)
    # Exercise the same schema-facing serialization used by the ordinary CLI.
    result = loads_validated_assembly(dump_assembly(result))
    validate_capabilities(result)
    return result, vector


def _artifacts(case: Path) -> dict[str, Any]:
    result = {}
    for path in sorted(case.rglob("*")):
        if path.is_symlink():
            raise ValueError("batch artifacts must not be symbolic links")
        if path.is_file() and path.name != "case_result.json":
            result[path.relative_to(case).as_posix()] = {
                "sha256": _file_digest(path),
                "bytes": path.stat().st_size,
            }
    return result


def run_batch(
    plan: str | Path,
    output: str | Path,
    *,
    prepare_only: bool = False,
    timeout: float = 2400.0,
    progress: Progress | None = None,
) -> dict[str, Any]:
    """Retain every row; refuse existing outputs and never retry/repair a design.

    A prepared row is schema/capability checked, not CAD validated. Build or
    preparation failures make the aggregate unsuccessful but do not drop later
    rows. Interruptions leave an incomplete manifest and are re-raised.
    """
    source = Path(plan).expanduser().resolve()
    try:
        raw = source.read_text(encoding="utf-8")
        node = yaml.compose(raw)
        expected = {"batch_version", "template", "design_space_version", "samples"}
        if (
            not isinstance(node, yaml.MappingNode)
            or len(node.value) != len(expected)
            or any(not isinstance(key, yaml.ScalarNode) for key, _ in node.value)
            or {key.value for key, _ in node.value} != expected
        ):
            raise ValueError("batch keys must be explicit, unique and known")
        document = yaml.safe_load(raw)
        if not isinstance(document, dict) or set(document) != {
            "batch_version",
            "template",
            "design_space_version",
            "samples",
        }:
            raise ValueError(
                "batch plan requires version, template, space and samples fields"
            )
        if document["batch_version"] != BATCH_VERSION:
            raise ValueError("unsupported batch_version")
        if not isinstance(document["template"], str) or not document["template"]:
            raise ValueError("template must be a nonempty path relative to the plan")
        samples = document["samples"]
        if not isinstance(samples, list) or not 1 <= len(samples) <= MAX_SAMPLES:
            raise ValueError(
                f"samples must contain 1 to {MAX_SAMPLES} explicit vectors"
            )
        # Reject non-JSON YAML types and nonfinite values, never coerce.
        _json(document)
        if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        template = load_validated_assembly(source.parent / document["template"])
        descriptor = _descriptor(template, document["design_space_version"])
    except (ValueError, TypeError, yaml.YAMLError) as error:
        raise HullFormError(f"invalid batch plan: {error}") from error

    destination = Path(output).expanduser().absolute()
    # No overwrite/resume: an interrupted or failed attempt is retained as evidence.
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "source_plan.yaml").write_text(raw, encoding="utf-8")
    portable_plan = {**document, "template": "template.yaml"}
    (destination / "plan.yaml").write_text(
        yaml.safe_dump(portable_plan, sort_keys=False), encoding="utf-8"
    )
    (destination / "template.yaml").write_text(
        dump_assembly(template), encoding="utf-8"
    )
    _save(destination / "design_space.json", descriptor)
    report: dict[str, Any] = {
        "batch_version": BATCH_VERSION,
        "classification": "geometry build batch; not a certified dataset",
        "mode": "prepare_only" if prepare_only else "build",
        "complete": False,
        "success": False,
        "started_at": utc_now(),
        "hullform_version": __version__,
        "batch_code_sha256": _file_digest(Path(__file__)),
        "package_code_sha256": {
            path.relative_to(Path(__file__).parents[1]).as_posix(): _file_digest(path)
            for path in sorted(Path(__file__).parents[1].rglob("*"))
            if path.is_file() and path.suffix in {".py", ".json"}
        },
        "plan_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        "descriptor_sha256": _digest(descriptor),
        "configuration": template.configuration.value,
        "active_mask": list(template.active_mask()),
        "relation_mask": list(template.relation_mask()),
        "options": {"backend": "ocp", "timeout_seconds": timeout},
        "label_policy": {
            "training_labels_accepted": False,
            "performance_labels": (
                "none; geometry only (no hydrostatics, CFD, resistance or seakeeping)"
            ),
        },
        "cases": [
            {
                "index": i,
                "requested_vector": sample,
                "status": "pending",
                "case_id": f"case_{i:04d}_{_digest([descriptor, sample])[:12]}",
            }
            for i, sample in enumerate(samples)
        ],
    }
    manifest = destination / "batch_manifest.json"
    _save(manifest, report)
    for row in report["cases"]:
        case = destination / row["case_id"]
        case.mkdir()
        row.update(status="running", stage="prepare", diagnostics=[])
        _save(manifest, report)
        if progress:
            progress(f"Batch {row['index'] + 1}/{len(samples)}: {row['case_id']}")
        try:
            assembly, vector = _decode(template, descriptor, row["requested_vector"])
            row.update(
                vector=vector,
                input_sha256=_digest(assembly.to_dict()),
                design_id=_digest([descriptor, assembly.to_dict()]),
            )
            (case / "input.yaml").write_text(dump_assembly(assembly), encoding="utf-8")
            _save(case / "normalized_input.json", assembly.to_dict())
            _save(case / "resolved_hulls.json", to_primitive(assembly.resolve()))
            if prepare_only:
                row.update(status="prepared")
            else:
                row["stage"] = "build"
                _save(manifest, report)
                result = build(
                    case / "input.yaml", case / "build", timeout=timeout, progress=progress
                )
                _save(case / "build_result.json", result.to_dict())
                row.update(
                    status="succeeded" if result.success else "failed",
                    diagnostics=list(result.diagnostics),
                )
        except KeyboardInterrupt:
            row.update(status="interrupted", diagnostics=["interrupted by user"])
            row["artifacts"] = _artifacts(case)
            _save(case / "case_result.json", row)
            _save(manifest, report)
            raise
        except Exception as error:
            row.update(
                status="failed",
                error_type=type(error).__name__,
                diagnostics=[str(error)],
            )
        row["artifacts"] = _artifacts(case)
        _save(case / "case_result.json", row)
        _save(manifest, report)
    report.update(
        complete=True,
        finished_at=utc_now(),
        success=all(
            r["status"] == ("prepared" if prepare_only else "succeeded")
            for r in report["cases"]
        ),
    )
    _save(manifest, report)
    return report
