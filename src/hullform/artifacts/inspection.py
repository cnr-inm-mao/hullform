"""Dependency-free, equal-metric SVG views of sampled inspection data."""

from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any

COLORS = ("#417992", "#bc783d", "#448b75")
Point = tuple[float, float]


def projection(point: list[float], azimuth: float, elevation: float) -> list[float]:
    a, e = math.radians(azimuth), math.radians(elevation)
    x, y, z = point
    return [
        x * math.cos(a) + y * math.sin(a),
        -x * math.sin(a) * math.sin(e)
        + y * math.cos(a) * math.sin(e)
        + z * math.cos(e),
        x * math.sin(a) * math.cos(e) - y * math.cos(a) * math.cos(e) + z * math.sin(e),
    ]


def viewport(points: list[Point], rect: tuple[float, float, float, float]) -> Any:
    """One common scale for both projected metric axes; fit every vertex."""
    xmin, xmax = min(p[0] for p in points), max(p[0] for p in points)
    ymin, ymax = min(p[1] for p in points), max(p[1] for p in points)
    x, y, w, h = rect
    scale = min(w / max(xmax - xmin, 1e-9), h / max(ymax - ymin, 1e-9)) * 0.94

    def transform(p: Point) -> Point:
        return (
            x + w / 2 + (p[0] - (xmin + xmax) / 2) * scale,
            y + h / 2 - (p[1] - (ymin + ymax) / 2) * scale,
        )

    return transform


def _text(x: float, y: float, value: str, size: int = 16) -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}">{html.escape(value)}</text>'


def _points(values: list[Point]) -> str:
    return " ".join(f"{x:.3f},{y:.3f}" for x, y in values)


def _svg(title: str, body: list[str], height: int) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 {height}" '
        'role="img">' + f"<title>{html.escape(title)}</title>"
        '<rect width="100%" height="100%" fill="#fbfcfe"/>'
        '<g font-family="sans-serif" fill="#172c3a">'
        + _text(35, 32, title, 22)
        + "".join(body)
        + "</g></svg>\n"
    )


def render_inspection(
    data: dict[str, Any], hulls: list[dict[str, Any]], output: Path
) -> dict[str, Any]:
    reference = next((h for h in hulls if h["role"] == "main_hull"), hulls[0])
    length = float(reference["geometry"]["principal_dimensions"]["length"])
    offset = length / 2 - float(reference["transform"]["x"])
    components = data["components"]
    legend = " | ".join(
        f"{i + 1}: {h['id']} ({h['role']})" for i, h in enumerate(hulls)
    )
    body = [_text(35, 60, legend, 14)]
    for view, (a, e, label) in enumerate(((20, 34, "Upper"), (155, -40, "Lower"))):
        projected: list[Point] = []
        facets = []
        for i, hull in enumerate(hulls):
            mesh = components[hull["id"]]["mesh"]
            vertices = [projection(p, a, e) for p in mesh["vertices"]]
            projected.extend((p[0], p[1]) for p in vertices)
            for triangle in mesh["triangles"]:
                pts = [vertices[j] for j in triangle]
                facets.append((sum(p[2] for p in pts) / 3, i, pts))
        transform = viewport(projected, (40, 100 + view * 430, 1320, 360))
        body.append(
            _text(
                35,
                90 + view * 430,
                label + " complete view — orthographic; equal metric scale",
            )
        )
        # Adjacent flat-filled triangles must not expose antialiased background
        # seams. Do not interpolate normals or change the scientific mesh.
        body.append('<g shape-rendering="crispEdges">')
        for _, i, pts in sorted(facets, key=lambda f: f[0]):
            u = [pts[1][j] - pts[0][j] for j in range(3)]
            v = [pts[2][j] - pts[0][j] for j in range(3)]
            n = [
                u[1] * v[2] - u[2] * v[1],
                u[2] * v[0] - u[0] * v[2],
                u[0] * v[1] - u[1] * v[0],
            ]
            shade = 0.5 + 0.5 * abs(n[2]) / max(math.sqrt(sum(x * x for x in n)), 1e-15)
            rgb = [int(int(COLORS[i][j : j + 2], 16) * shade) for j in (1, 3, 5)]
            color = "#" + "".join(f"{c:02x}" for c in rgb)
            poly = _points([transform((p[0], p[1])) for p in pts])
            body.append(f'<polygon points="{poly}" fill="{color}"/>')
        body.append("</g>")
    body.append(
        _text(
            35,
            955,
            "Display mesh only; shading is not a fairness test. "
            "Bare hulls; no operational yacht/USV acceptance.",
            14,
        )
    )
    (output / "complete_hull.svg").write_text(
        _svg("Complete hull / assembly", body, 980), encoding="utf-8"
    )

    body = [_text(35, 60, legend, 14)]
    for panel, (family, axes) in enumerate(
        (("buttocks", (0, 2)), ("waterlines", (0, 1)), ("stations", (1, 2)))
    ):
        curves: list[tuple[int, list[Point]]] = []
        extents = []
        for i, hull in enumerate(hulls):
            component = components[hull["id"]]
            for p in component["mesh"]["vertices"]:
                q = [p[0] + offset, p[1], p[2]]
                extents.append((q[axes[0]], q[axes[1]]))
            for row in component["lines"][family]:
                for line in row["polylines"]:
                    points = [[p[0] + offset, p[1], p[2]] for p in line["points_m"]]
                    curves.append((i, [(p[axes[0]], p[axes[1]]) for p in points]))
        y = 100 + panel * 320
        transform = viewport(extents, (80, y + 25, 1220, 225))
        body.append(
            _text(35, y, family.title() + " — exact OCC cuts, sampled for display")
        )
        for i, curve_points in curves:
            poly = _points([transform(p) for p in curve_points])
            body.append(
                f'<polyline points="{poly}" fill="none" '
                f'stroke="{COLORS[i]}" stroke-width="0.65" opacity="0.8"/>'
            )
        xmin, xmax = min(p[0] for p in extents), max(p[0] for p in extents)
        ymin, ymax = min(p[1] for p in extents), max(p[1] for p in extents)
        for tick in range(6):
            value = xmin + (xmax - xmin) * tick / 5
            px, py = transform((value, ymin))
            body.append(_text(px, py + 20, f"{value:g}", 12))
        for value in (ymin, ymax):
            px, py = transform((xmin, value))
            body.append(_text(px - 55, py, f"{value:g}", 12))
        if axes[0] == 0:
            for value, name in ((0.0, "AP / 0"), (length, "FP / 1")):
                px, py = transform((value, ymax))
                body.append(_text(px - 20, py - 7, name, 12))
            label = f"x from reference AP [m]; x_AP / Lpp = x / {length:g}"
        else:
            label = "assembly y [m]"
        body.append(
            _text(
                350,
                y + 285,
                label + " | " + ("z [m]" if axes[1] == 2 else "assembly y [m]"),
                14,
            )
        )
    body.append(
        _text(
            35,
            1075,
            "25 stations + 12 waterlines + 25 buttocks per hull. "
            "Missing/open interior cuts fail; G2/global fairness not certified.",
            14,
        )
    )
    (output / "lines_plan.svg").write_text(
        _svg("Complete lines plan", body, 1100), encoding="utf-8"
    )
    return {
        "orthographic_equal_metric_scale": True,
        "mesh_shading": "flat",
        "normal_averaging": False,
        "polygon_shape_rendering": "crispEdges",
        "x_offset_m": offset,
        "reference_hull": reference["id"],
        "reference_Lpp_m": length,
        "perpendiculars": {
            h["id"]: {
                "AP_m": h["transform"]["x"]
                + offset
                - h["geometry"]["principal_dimensions"]["length"] / 2,
                "FP_m": h["transform"]["x"]
                + offset
                + h["geometry"]["principal_dimensions"]["length"] / 2,
            }
            for h in hulls
        },
    }


def render_index(output: Path, report: dict[str, Any]) -> None:
    status = "COMPLETE" if report["success"] else "FAILED / INCOMPLETE"
    images = "".join(
        f'<h2>{title}</h2><img src="{name}" alt="{title}">'
        for name, title in (
            ("complete_hull.svg", "Complete hull"),
            ("lines_plan.svg", "Stations, waterlines, buttocks"),
        )
        if (output / name).is_file()
    )
    diagnostics = html.escape(json.dumps(report, indent=2, ensure_ascii=False))
    links = "".join(
        f'<li><a href="source/{html.escape(name)}">{html.escape(name)}</a></li>'
        for name in report["source_files"]
        if name.endswith(".json")
    )
    display = ""
    if "display_sampling" in report:
        sampling = report["display_sampling"]
        description = (
            f"Display mesh: {sampling['mesh_linear_deflection_mm']:g} mm absolute / "
            f"{sampling['mesh_angular_deflection_rad']:g} rad; "
            f"{sum(c['triangles'] for c in report['display_mesh_counts'].values()):,} "
            "triangles. Flat shading, no averaged normals. These are display "
            "settings, not measured CAD error bounds or a fairness certificate."
        )
        display = "<p>" + html.escape(description) + "</p>"
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>HullForm inspection</title><style>body{font:16px system-ui;"
        "margin:2em auto;max-width:1400px;padding:0 1em;color:#172c3a}img{width:100%}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#eef3f7;padding:1em}"
        "</style><h1>HullForm inspection: " + status + "</h1>"
        "<p>Inspection completion is not scientific acceptance. Geometry is not "
        "rebuilt. The source construction and validation reports are linked, not rerun. "
        "No G2 or global fairness certification.</p>"
        + display
        + images
        + "<h2>Source build reports (unchanged)</h2><ul>"
        + links
        + "</ul>"
        "<h2>Inspection and coverage report</h2><pre>" + diagnostics + "</pre></html>",
        encoding="utf-8",
    )
