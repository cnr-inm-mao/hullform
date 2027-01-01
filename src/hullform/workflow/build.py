"""OCP geometry build: request, isolated worker, artifact verification.

HullForm builds closed OpenCASCADE solids and exports them as BRep, STEP,
IGES and STL. Hydrostatics are out of scope (see the HullStat project).
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hullform import __version__
from hullform.artifacts.manifest import utc_now
from hullform.backends.ocp.worker import ARTIFACTS, SCHEMA, code_hashes, save, sha
from hullform.geometry.displacement_contract import PROFILE as DISPLACEMENT_PROFILE
from hullform.geometry.displacement_contract import (
    validate_assembly as validate_displacement_assembly,
)
from hullform.geometry.displacement_terminal import displacement_surface_payload
from hullform.geometry.ocp_family import (
    assembly_point,
    is_versioned,
    reference_projection,
    provenance,
    resolved,
)
from hullform.io.yaml import load_validated_assembly
from hullform.model._utils import to_primitive
from hullform.model.assembly import AssemblySpec
from hullform.model.errors import BuildError, UnsupportedFeatureError

Progress = Callable[[str], None]
REQUEST_PROTOCOL_VERSION = 1


@dataclass(frozen=True, slots=True)
class ProcessResult:
    command: tuple[str, ...]
    working_directory: Path | None
    return_code: int | None
    timed_out: bool


@dataclass(frozen=True, slots=True)
class BuildResult:
    success: bool
    output_directory: Path
    response: dict[str, Any] | None
    process: ProcessResult | None
    diagnostics: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        process = self.process
        return {
            "success": self.success,
            "output_directory": str(self.output_directory),
            "response": self.response,
            "diagnostics": list(self.diagnostics),
            "process": {
                "command": list(process.command) if process else [],
                "return_code": process.return_code if process else None,
                "timed_out": process.timed_out if process else False,
                "working_directory": (
                    str(process.working_directory)
                    if process and process.working_directory
                    else None
                ),
            },
        }

    def format_human(self) -> str:
        status = "completed" if self.success else "failed"
        lines = [f"HullForm build {status}.", f"Output: {self.output_directory}"]
        if self.diagnostics:
            lines.append("Diagnostics:")
            lines.extend(f"  - {item}" for item in self.diagnostics)
        return "\n".join(lines) + "\n"


def _projected(assembly: AssemblySpec) -> AssemblySpec:
    """The reference-family projection used for checks (identity for the reference family)."""
    try:
        return reference_projection(assembly)
    except ValueError as error:
        raise UnsupportedFeatureError(str(error)) from error


def validate_capabilities(assembly: AssemblySpec) -> str:
    """Return the geometry profile, or raise for designs HullForm cannot build."""
    projected = _projected(assembly)
    try:
        validate_displacement_assembly(
            {
                "configuration": projected.configuration.value,
                "schema_version": projected.schema_version,
                "resolved_hulls": resolved(projected),
            }
        )
    except ValueError as error:
        raise UnsupportedFeatureError(str(error)) from error
    return DISPLACEMENT_PROFILE


def _git_commit() -> str | None:
    repository = next(
        (p for p in Path(__file__).resolve().parents if (p / ".git").exists()), None
    )
    if repository is None:
        return None
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repository, capture_output=True,
            text=True, check=False, timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = completed.stdout.strip()
    return value if completed.returncode == 0 and value else None


def create_build_request(assembly: AssemblySpec, *, output_directory: Path) -> dict[str, Any]:
    """The worker request: resolved hulls, master control nets and design identity.

    A monotone-transom design is checked and its source nets computed through
    its reference-family projection; the request keeps the actual design and
    records the projection in ``geometry_family_provenance``.
    """
    profile = validate_capabilities(assembly)
    projected = _projected(assembly)
    projected_hulls = resolved(projected)
    request: dict[str, Any] = {
        "protocol_version": REQUEST_PROTOCOL_VERSION,
        "geometry_profile": profile,
        "output_directory": str(output_directory.resolve()),
        "assembly": {
            "name": assembly.name,
            "configuration": assembly.configuration.value,
            "schema_version": assembly.schema_version,
            "resolved_hulls": projected_hulls,
        },
    }
    point = validate_displacement_assembly(request["assembly"])
    surface = displacement_surface_payload(projected_hulls, point)
    request["surface_geometry"] = surface
    actual_hulls = resolved(assembly)
    if is_versioned(actual_hulls):
        request["assembly"]["resolved_hulls"] = actual_hulls
        identity = provenance(request["assembly"], surface)
        if (surface["point"] != identity["reference_validation_point"]
                or surface["design_sha256"] != identity["reference_projection_sha256"]):
            raise BuildError("reference projection identity mismatch")
        surface["point"] = assembly_point(identity)
        surface["design_sha256"] = identity["design_sha256"]
        request["geometry_family_provenance"] = identity
    return request


def _hull_instances(assembly: AssemblySpec) -> list[dict[str, Any]]:
    return [
        {
            "id": hull.id,
            "slot": hull.slot.value,
            "role": hull.role.value,
            "side": hull.side.value,
            "relation_kind": hull.relation_kind.value,
            "relation_source": hull.relation_source,
            "transform": to_primitive(hull.transform),
        }
        for hull in assembly.resolve()
    ]


def build(
    config: str | Path,
    output: str | Path,
    *,
    timeout: float = 2400.0,
    progress: Progress | None = None,
) -> BuildResult:
    """Build one design into a new output directory (never overwritten)."""
    source = Path(config).expanduser().resolve()
    destination = Path(output).expanduser().resolve()
    assembly = load_validated_assembly(source)
    if isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    validate_capabilities(assembly)  # reject before creating any output
    started_at = utc_now()
    destination.mkdir(parents=True, exist_ok=False)
    try:
        request = create_build_request(assembly, output_directory=destination)
        identity = request.get("geometry_family_provenance")
        request["code_sha256"] = code_hashes()
        save(destination / "ocp_request.json", request)
        request_sha = sha(destination / "ocp_request.json")
        command = (sys.executable, "-m", "hullform.backends.ocp.worker", str(destination))
        if progress:
            progress("Launching isolated OCP worker.")
        with (destination / "worker.stdout.log").open("wb") as stdout, \
                (destination / "worker.stderr.log").open("wb") as stderr:
            try:
                completed = subprocess.run(command, stdout=stdout, stderr=stderr,
                                           timeout=timeout, check=False)
                rc, timed_out = completed.returncode, False
            except subprocess.TimeoutExpired:
                rc, timed_out = None, True
        diagnostics: list[str] = []
        response = None
        if timed_out:
            diagnostics.append("OCP worker timed out; partial artifacts are diagnostic only.")
        elif rc != 0:
            diagnostics.append("OCP worker failed; inspect worker.stderr.log.")
        else:
            try:
                response = json.loads((destination / "ocp_result.json").read_text(encoding="utf-8"))
                expected = set(ARTIFACTS)
                if (response["schema"] != SCHEMA or response["success"] is not True
                        or response["request_sha256"] != request_sha
                        or sha(destination / "ocp_request.json") != request_sha
                        or response["code_sha256"] != request["code_sha256"]
                        or response.get("geometry_family_provenance") != identity
                        or set(response["files"]) != expected
                        or any(sha(destination / n) != response["files"][n] for n in expected)):
                    raise ValueError("OCP result identity or artifact mismatch")
            except (OSError, ValueError, TypeError, KeyError) as error:
                diagnostics.append(str(error))
        success = not diagnostics
        process = ProcessResult(command, destination, rc, timed_out)
        manifest: dict[str, Any] = {
            "schema": SCHEMA,
            "backend": "ocp",
            "hullform_version": __version__,
            "hullform_commit": _git_commit(),
            "source_config_path": str(source),
            "source_config_sha256": sha(source),
            "normalized_input": assembly.to_dict(),
            "configuration": assembly.configuration.value,
            "geometry_profile": request["geometry_profile"],
            "hull_instances": _hull_instances(assembly),
            "coordinates": to_primitive(assembly.coordinate_system),
            "units": {"input_length": "m", "CAD_length": "mm"},
            "timestamps": {"started_at": started_at, "finished_at": utc_now()},
            "success": success,
            "runtime": response["runtime"] if success else None,
            "output_files": response["files"] if success else {},
            "request_sha256": request_sha,
        }
        if identity is not None:
            manifest["geometry_family_provenance"] = identity
        save(destination / "geometry_manifest.json", manifest)
        result = BuildResult(success, destination, response, process, tuple(diagnostics))
        save(destination / "build_diagnostic.json", result.to_dict())
        return result
    except Exception as error:
        save(destination / "build_diagnostic.json",
             {"success": False, "backend": "ocp", "diagnostics": [str(error)]})
        raise
