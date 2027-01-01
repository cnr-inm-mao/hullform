"""Runtime check for the OCP-only installation (`hullform doctor`)."""
from __future__ import annotations

import importlib.metadata
import platform
import sys
from typing import Any

from hullform import __version__

OCP_DISTRIBUTION = "cadquery-ocp"
OCP_PIN = "7.9.3.1.1"


def _version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def diagnose() -> dict[str, Any]:
    checks: dict[str, Any] = {}
    ocp = _version(OCP_DISTRIBUTION)
    checks["ocp_distribution"] = {"version": ocp, "required": OCP_PIN, "ok": ocp == OCP_PIN}
    try:
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.BRepCheck import BRepCheck_Analyzer

        ok = BRepCheck_Analyzer(BRepPrimAPI_MakeBox(1.0, 1.0, 1.0).Shape()).IsValid()
        checks["ocp_kernel"] = {"ok": bool(ok)}
    except Exception as error:  # reported, not raised
        checks["ocp_kernel"] = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    for name in ("numpy", "scipy", "PyYAML", "jsonschema"):
        version = _version(name)
        checks[name] = {"version": version, "ok": version is not None}
    return {
        "hullform_version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "checks": checks,
        "ok": all(c["ok"] for c in checks.values()),
    }


def format_human(report: dict[str, Any]) -> str:
    lines = [f"HullForm {report['hullform_version']} on Python {report['python']} ({report['platform']})"]
    for name, check in report["checks"].items():
        detail = check.get("version") or check.get("error") or ""
        lines.append(f"  [{'ok' if check['ok'] else 'FAIL'}] {name} {detail}".rstrip())
    lines.append("Environment ready." if report["ok"] else "Environment incomplete.")
    return "\n".join(lines) + "\n"
