"""Master-section control nets by constrained, regularized least squares.

For each hull side the host fits a bicubic B-spline control net to the
analytical round-bilge section law, balancing fidelity against a small bending
energy on the fixed tensor-product basis, and serializes the poles for the OCP
worker. The solve is deterministic: the same design gives the same poles.
"""

from __future__ import annotations

import json
import math
import os
import pickle
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import Any, Literal

from hullform.geometry.bspline import (
    BSplineBasis,
    ControlNet,
    Point3,
    quadrature_points,
)

Side = Literal["port", "starboard"]
SIDES: tuple[Side, Side] = ("port", "starboard")
Matrix = list[list[float]]
Vector = list[float]

U_DEGREE = 3
V_DEGREE = 3
U_KNOTS = (0.0, 0.04, 0.10, 0.20, 0.35, 0.50, 0.65, 0.80, 0.90, 0.96, 1.0)
U_MULTIPLICITIES = (4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 4)
V_KNOTS = (0.0, 0.12, 0.30, 0.50, 0.70, 0.88, 1.0)
V_MULTIPLICITIES = (4, 1, 1, 1, 1, 1, 4)
U_BASIS = BSplineBasis(U_DEGREE, U_KNOTS, U_MULTIPLICITIES)
V_BASIS = BSplineBasis(V_DEGREE, V_KNOTS, V_MULTIPLICITIES)
U_POLE_COUNT = U_BASIS.pole_count
V_POLE_COUNT = V_BASIS.pole_count

SEMANTIC_ROWS = (
    "keel_boundary",
    "keel_tangent_handle",
    "lower_bottom_deadrise",
    "lower_bilge",
    "bilge_body_fullness",
    "mid_upper_side",
    "upper_side_pre_deck",
    "flare_tangent_handle",
    "deck_boundary",
)
INTERIOR_ROWS = (2, 3, 4, 5, 6)
SECTION_TARGET_SAMPLES = 241
LONGITUDINAL_TARGET_SAMPLES = 101
FIDELITY_U_SAMPLES = 25
FIDELITY_V_SAMPLES = 29
MINIMUM_HANDLE_RATIO = 1.0e-4


@dataclass(frozen=True, slots=True)
class FairingWeights:
    """Dimensionless weights of the fairing objective."""

    bending: float
    uu: float = 1.0
    uv: float = 2.0
    vv: float = 1.0
    keel_handle: float = 0.01
    flare_handle: float = 0.01
    lower_body: float = 1.3
    bilge_body: float = 1.2
    upper_side: float = 1.1
    fidelity: float = 1.0

    def to_dict(self) -> dict[str, float]:
        return {
            "w_fidelity": self.fidelity,
            "w_bending": self.bending,
            "w_uu": self.uu,
            "w_uv": self.uv,
            "w_vv": self.vv,
            "keel_handle_regularization": self.keel_handle,
            "flare_handle_regularization": self.flare_handle,
            "lower_body_fidelity": self.lower_body,
            "bilge_body_fidelity": self.bilge_body,
            "upper_side_fidelity": self.upper_side,
        }


# The fixed production weights (selected during development by a bounded
# search over twelve candidates; the search is not part of the package).
PRODUCTION_WEIGHTS = FairingWeights(
    7.0e-8,
    keel_handle=0.004,
    flare_handle=0.006,
)


@dataclass(slots=True)
class QuadraticFamily:
    normal: Matrix
    right: Vector
    constant: float = 0.0
    residual_count: int = 0


def _zeros(size: int) -> QuadraticFamily:
    return QuadraticFamily([[0.0] * size for _ in range(size)], [0.0] * size)


def _dot(left: Point3, right: Point3) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def _subtract(left: Point3, right: Point3) -> Point3:
    return tuple(a - b for a, b in zip(left, right, strict=True))  # type: ignore[return-value]


def _cross(left: Point3, right: Point3) -> Point3:
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def _norm(vector: Point3) -> float:
    return math.sqrt(_dot(vector, vector))


def _unit(vector: Point3) -> Point3:
    magnitude = _norm(vector)
    if magnitude <= 1.0e-15:
        raise ValueError("cannot normalize a degenerate vector")
    return tuple(value / magnitude for value in vector)  # type: ignore[return-value]


def _distance(left: Point3, right: Point3) -> float:
    return _norm(_subtract(left, right))


def _rms(values: list[float]) -> float:
    return math.sqrt(sum(value * value for value in values) / len(values))


def _solve_linear(matrix: Matrix, right: Vector) -> tuple[Vector, dict[str, float]]:
    """Solve a deterministic dense system with scaled partial pivoting."""
    size = len(right)
    rows = [[*row, right[index]] for index, row in enumerate(matrix)]
    scales = [max(abs(value) for value in row[:-1]) for row in rows]
    minimum_pivot = math.inf
    maximum_pivot = 0.0
    for column in range(size):
        pivot = max(
            range(column, size),
            key=lambda index: (
                abs(rows[index][column]) / scales[index] if scales[index] else 0.0
            ),
        )
        pivot_value = abs(rows[pivot][column])
        if pivot_value <= 1.0e-14:
            raise RuntimeError("surface-aware quadratic system is singular")
        rows[column], rows[pivot] = rows[pivot], rows[column]
        scales[column], scales[pivot] = scales[pivot], scales[column]
        diagonal = rows[column][column]
        minimum_pivot = min(minimum_pivot, abs(diagonal))
        maximum_pivot = max(maximum_pivot, abs(diagonal))
        for row_index in range(column + 1, size):
            factor = rows[row_index][column] / diagonal
            if factor == 0.0:
                continue
            rows[row_index][column] = 0.0
            for index in range(column + 1, size + 1):
                rows[row_index][index] -= factor * rows[column][index]
    solution = [0.0] * size
    for row_index in range(size - 1, -1, -1):
        solution[row_index] = (
            rows[row_index][-1]
            - sum(
                rows[row_index][column] * solution[column]
                for column in range(row_index + 1, size)
            )
        ) / rows[row_index][row_index]
    return solution, {
        "minimum_absolute_pivot": minimum_pivot,
        "maximum_absolute_pivot": maximum_pivot,
        "pivot_ratio_condition_indicator": maximum_pivot / minimum_pivot,
    }


def _least_squares(
    rows: list[list[float]], values: list[float], *, ridge: float = 1.0e-12
) -> tuple[float, ...]:
    size = len(rows[0])
    normal = [[0.0] * size for _ in range(size)]
    right = [0.0] * size
    for coefficients, target in zip(rows, values, strict=True):
        for row_index, row_value in enumerate(coefficients):
            right[row_index] += row_value * target
            for column_index, column_value in enumerate(coefficients):
                normal[row_index][column_index] += row_value * column_value
    for index in range(size):
        normal[index][index] += ridge
    return tuple(_solve_linear(normal, right)[0])


def _constrained_curve_fit(
    parameters: tuple[float, ...],
    targets: list[float],
    constraints: tuple[tuple[float, float], ...],
    *,
    fairing_weight: float = 0.025,
) -> tuple[float, ...]:
    size = U_POLE_COUNT
    normal = [[0.0] * size for _ in range(size)]
    right = [0.0] * size
    for parameter, target in zip(parameters, targets, strict=True):
        basis = U_BASIS.values(parameter)
        for row_index, row_value in enumerate(basis):
            right[row_index] += row_value * target
            for column_index, column_value in enumerate(basis):
                normal[row_index][column_index] += row_value * column_value
    # Historical independent-row regularizer; used only to reproduce the baseline.
    for offset in range(size - 2):
        coefficients = {offset: 1.0, offset + 1: -2.0, offset + 2: 1.0}
        for row_index, row_value in coefficients.items():
            for column_index, column_value in coefficients.items():
                normal[row_index][column_index] += (
                    fairing_weight * row_value * column_value
                )
    for index in range(size):
        normal[index][index] += 1.0e-12
    total = size + len(constraints)
    system = [[0.0] * total for _ in range(total)]
    system_right = [0.0] * total
    for row_index in range(size):
        system_right[row_index] = right[row_index]
        system[row_index][:size] = normal[row_index]
    for constraint_index, (parameter, target) in enumerate(constraints):
        kkt_index = size + constraint_index
        basis = U_BASIS.values(parameter)
        system_right[kkt_index] = target
        for column_index, value in enumerate(basis):
            system[column_index][kkt_index] = value
            system[kkt_index][column_index] = value
    return tuple(_solve_linear(system, system_right)[0][:size])


def section_dimensions(
    geometry: dict[str, Any], longitudinal_fraction: float
) -> tuple[float, float, float]:
    """Return local x, half-beam, and depth in metres."""
    dimensions = geometry["principal_dimensions"]
    xi = 2.0 * longitudinal_fraction - 1.0
    taper_base = max(0.0, 1.0 - xi * xi)
    taper = max(
        0.035,
        taper_base ** float(geometry["longitudinal_shape"]["fullness"]),
    )
    return (
        (longitudinal_fraction - 0.5) * float(dimensions["length"]),
        0.5 * float(dimensions["beam"]) * taper,
        float(dimensions["depth"]) * (0.72 + 0.28 * taper),
    )


def local_flare_angle(
    reference_angle: float,
    local_half_beam: float,
    reference_half_beam: float,
    local_depth: float,
    reference_depth: float,
) -> float:
    scale = (local_half_beam / reference_half_beam) * (reference_depth / local_depth)
    return math.degrees(math.atan(scale * math.tan(math.radians(reference_angle))))


def analytic_side_point(
    geometry: dict[str, Any], side: Side, u: float, t: float
) -> Point3:
    x, half_beam, depth = section_dimensions(geometry, u)
    descriptor = geometry["section"][side]
    fullness = float(descriptor["fullness"])
    round_width = (1.0 - (1.0 - t) ** fullness) ** (1.0 / fullness)
    height_ratio = (
        t
        + (half_beam / depth)
        * math.tan(math.radians(float(descriptor["deadrise_angle"])))
        * round_width**2
        * (1.0 - t) ** 2
    )
    width_ratio = (
        round_width
        - math.tan(math.radians(float(descriptor["flare_angle"]))) * (1.0 - t) * t**2
    )
    sign = 1.0 if side == "port" else -1.0
    return x, sign * half_beam * width_ratio, depth * height_ratio


def _arc_targets(
    geometry: dict[str, Any], side: Side, u: float
) -> tuple[tuple[float, float, Point3], ...]:
    sampled = tuple(
        (
            index / float(SECTION_TARGET_SAMPLES - 1),
            analytic_side_point(
                geometry,
                side,
                u,
                index / float(SECTION_TARGET_SAMPLES - 1),
            ),
        )
        for index in range(SECTION_TARGET_SAMPLES)
    )
    lengths = [0.0]
    for left, right in pairwise(sampled):
        lengths.append(lengths[-1] + _distance(left[1], right[1]))
    total = lengths[-1]
    return tuple(
        (length / total, analytic_t, point)
        for length, (analytic_t, point) in zip(lengths, sampled, strict=True)
    )


def arc_target_point(
    geometry: dict[str, Any], side: Side, u: float, v: float
) -> Point3:
    return _interpolate_arc_targets(_arc_targets(geometry, side, u), v)


def _interpolate_arc_targets(
    targets: tuple[tuple[float, float, Point3], ...], v: float
) -> Point3:
    if v <= 0.0:
        return targets[0][2]
    if v >= 1.0:
        return targets[-1][2]
    for left, right in pairwise(targets):
        if left[0] <= v <= right[0]:
            span = right[0] - left[0]
            fraction = 0.0 if span == 0.0 else (v - left[0]) / span
            return tuple(
                left[2][axis] + fraction * (right[2][axis] - left[2][axis])
                for axis in range(3)
            )  # type: ignore[return-value]
    raise RuntimeError("arc-length target interpolation failed")


def _semantic_section_controls(
    geometry: dict[str, Any], side: Side, u: float
) -> tuple[Point3, ...]:
    x, half_beam, depth = section_dimensions(geometry, u)
    dimensions = geometry["principal_dimensions"]
    descriptor = geometry["section"][side]
    sign = 1.0 if side == "port" else -1.0
    local_flare = local_flare_angle(
        float(descriptor["flare_angle"]),
        half_beam,
        0.5 * float(dimensions["beam"]),
        depth,
        float(dimensions["depth"]),
    )
    radians = math.radians(local_flare)
    keel_handle = 0.09 * half_beam
    deck_handle = 0.05 * depth
    fixed = {
        0: (0.0, 0.0),
        1: (sign * keel_handle, 0.0),
        7: (
            sign * half_beam - sign * deck_handle * math.sin(radians),
            depth - deck_handle * math.cos(radians),
        ),
        8: (sign * half_beam, depth),
    }
    rows: list[list[float]] = []
    y_values: list[float] = []
    z_values: list[float] = []
    for arc_fraction, _analytic_t, point in _arc_targets(geometry, side, u)[1:-1]:
        basis = V_BASIS.values(arc_fraction)
        rows.append([basis[index] for index in INTERIOR_ROWS])
        y_values.append(
            point[1] - sum(basis[index] * fixed[index][0] for index in fixed)
        )
        z_values.append(
            point[2] - sum(basis[index] * fixed[index][1] for index in fixed)
        )
    # This small historical row penalty reproduces the retained feature baseline.
    for offset in range(len(INTERIOR_ROWS) - 2):
        coefficients = [0.0] * len(INTERIOR_ROWS)
        coefficients[offset : offset + 3] = [1.0, -2.0, 1.0]
        scale = math.sqrt(0.002)
        rows.append([scale * value for value in coefficients])
        y_values.append(0.0)
        z_values.append(0.0)
    interior_y = _least_squares(rows, y_values)
    interior_z = _least_squares(rows, z_values)
    controls: list[Point3] = []
    for index in range(V_POLE_COUNT):
        if index in fixed:
            y, z = fixed[index]
        else:
            local_index = INTERIOR_ROWS.index(index)
            y, z = interior_y[local_index], interior_z[local_index]
        controls.append((x, y, z))
    return tuple(controls)


def independent_feature_control_net(geometry: dict[str, Any], side: Side) -> ControlNet:
    """Reproduce the retained independent feature-driven 13x9 baseline."""
    parameters = tuple(
        index / float(LONGITUDINAL_TARGET_SAMPLES - 1)
        for index in range(LONGITUDINAL_TARGET_SAMPLES)
    )
    sections = tuple(
        _semantic_section_controls(geometry, side, parameter)
        for parameter in parameters
    )
    length = float(geometry["principal_dimensions"]["length"])
    x_controls = tuple((value - 0.5) * length for value in U_BASIS.greville_abscissae)
    rows: list[tuple[Point3, ...]] = []
    constraint_indices = (0, (len(parameters) - 1) // 2, len(parameters) - 1)
    for v_index in range(V_POLE_COUNT):
        target_y = [section[v_index][1] for section in sections]
        target_z = [section[v_index][2] for section in sections]
        if v_index == 0:
            y_controls = (0.0,) * U_POLE_COUNT
            z_controls = (0.0,) * U_POLE_COUNT
        else:
            y_controls = _constrained_curve_fit(
                parameters,
                target_y,
                tuple(
                    (parameters[index], target_y[index]) for index in constraint_indices
                ),
            )
            z_controls = _constrained_curve_fit(
                parameters,
                target_z,
                tuple(
                    (parameters[index], target_z[index]) for index in constraint_indices
                ),
            )
        rows.append(
            tuple(
                (x_controls[index], y_controls[index], z_controls[index])
                for index in range(U_POLE_COUNT)
            )
        )
    return tuple(
        tuple(rows[v_index][u_index] for v_index in range(V_POLE_COUNT))
        for u_index in range(U_POLE_COUNT)
    )


VariableKey = tuple[str, int, int]


@dataclass(slots=True)
class SurfaceFairingProblem:
    geometry: dict[str, Any]
    side: Side
    initial_net: ControlNet
    variable_keys: tuple[VariableKey, ...]
    variable_index: dict[VariableKey, int]
    keel_directions: tuple[Point3, ...]
    flare_directions: tuple[Point3, ...]
    initial_keel_handles: tuple[float, ...]
    initial_flare_handles: tuple[float, ...]
    minimum_handle: float
    families: dict[str, QuadraticFamily]
    longitudinal_scale: float
    transverse_scale: float

    @classmethod
    def create(cls, geometry: dict[str, Any], side: Side) -> SurfaceFairingProblem:
        initial = independent_feature_control_net(geometry, side)
        keys = tuple(
            [
                ("pole", u, v * 10 + axis)
                for v in INTERIOR_ROWS
                for u in range(U_POLE_COUNT)
                for axis in (1, 2)
            ]
            + [("keel_handle", u, 0) for u in range(U_POLE_COUNT)]
            + [("flare_handle", u, 0) for u in range(U_POLE_COUNT)]
        )
        index = {key: position for position, key in enumerate(keys)}
        keel_vectors = tuple(
            _subtract(initial[u][1], initial[u][0]) for u in range(U_POLE_COUNT)
        )
        flare_vectors = tuple(
            _subtract(initial[u][8], initial[u][7]) for u in range(U_POLE_COUNT)
        )
        keel_handles = tuple(_norm(vector) for vector in keel_vectors)
        flare_handles = tuple(_norm(vector) for vector in flare_vectors)
        keel_directions = tuple(_unit(vector) for vector in keel_vectors)
        flare_directions = tuple(_unit(vector) for vector in flare_vectors)
        length = float(geometry["principal_dimensions"]["length"])
        half_beam = 0.5 * float(geometry["principal_dimensions"]["beam"])
        depth = float(geometry["principal_dimensions"]["depth"])
        transverse = math.hypot(half_beam, depth)
        problem = cls(
            geometry=geometry,
            side=side,
            initial_net=initial,
            variable_keys=keys,
            variable_index=index,
            keel_directions=keel_directions,
            flare_directions=flare_directions,
            initial_keel_handles=keel_handles,
            initial_flare_handles=flare_handles,
            minimum_handle=MINIMUM_HANDLE_RATIO * transverse,
            families={},
            longitudinal_scale=length,
            transverse_scale=transverse,
        )
        problem.families = problem._build_families()
        return problem

    @property
    def size(self) -> int:
        return len(self.variable_keys)

    def _pole_expression(
        self, u_index: int, v_index: int, axis: int
    ) -> tuple[float, dict[int, float]]:
        if axis == 0:
            return self.initial_net[u_index][v_index][0], {}
        if v_index in INTERIOR_ROWS:
            key = ("pole", u_index, v_index * 10 + axis)
            return 0.0, {self.variable_index[key]: 1.0}
        if v_index == 1:
            fixed = self.initial_net[u_index][0][axis]
            coefficient = self.keel_directions[u_index][axis]
            key = ("keel_handle", u_index, 0)
            return fixed, {self.variable_index[key]: coefficient}
        if v_index == 7:
            fixed = self.initial_net[u_index][8][axis]
            coefficient = -self.flare_directions[u_index][axis]
            key = ("flare_handle", u_index, 0)
            return fixed, {self.variable_index[key]: coefficient}
        return self.initial_net[u_index][v_index][axis], {}

    def _surface_expression(
        self, u_values: tuple[float, ...], v_values: tuple[float, ...], axis: int
    ) -> tuple[float, dict[int, float]]:
        fixed = 0.0
        coefficients: dict[int, float] = {}
        for u_index, u_weight in enumerate(u_values):
            if u_weight == 0.0:
                continue
            for v_index, v_weight in enumerate(v_values):
                weight = u_weight * v_weight
                if weight == 0.0:
                    continue
                pole_fixed, pole_coefficients = self._pole_expression(
                    u_index, v_index, axis
                )
                fixed += weight * pole_fixed
                for variable, coefficient in pole_coefficients.items():
                    coefficients[variable] = (
                        coefficients.get(variable, 0.0) + weight * coefficient
                    )
        return fixed, coefficients

    @staticmethod
    def _add_residual(
        family: QuadraticFamily,
        coefficients: dict[int, float],
        target: float,
        weight: float,
    ) -> None:
        if weight <= 0.0:
            return
        family.constant += weight * target * target
        family.residual_count += 1
        items = tuple(coefficients.items())
        for row, row_value in items:
            family.right[row] += weight * row_value * target
            for column, column_value in items:
                family.normal[row][column] += weight * row_value * column_value

    def _build_families(self) -> dict[str, QuadraticFamily]:
        families = {
            name: _zeros(self.size)
            for name in (
                "fidelity_lower",
                "fidelity_bilge",
                "fidelity_upper",
                "bending_uu",
                "bending_uv",
                "bending_vv",
                "handle_keel",
                "handle_flare",
            )
        }
        fidelity_weight = 1.0 / (FIDELITY_U_SAMPLES * FIDELITY_V_SAMPLES)
        for u_index in range(FIDELITY_U_SAMPLES):
            u = u_index / float(FIDELITY_U_SAMPLES - 1)
            u_values = U_BASIS.values(u)
            # One section sampling per station; arc_target_point(u, v) would
            # repeat it for every v with identical arithmetic.
            section_targets = _arc_targets(self.geometry, self.side, u)
            for v_index in range(FIDELITY_V_SAMPLES):
                v = v_index / float(FIDELITY_V_SAMPLES - 1)
                v_values = V_BASIS.values(v)
                target = _interpolate_arc_targets(section_targets, v)
                region = "lower" if v < 0.34 else "bilge" if v < 0.70 else "upper"
                family = families[f"fidelity_{region}"]
                for axis in range(3):
                    fixed, coefficients = self._surface_expression(
                        u_values, v_values, axis
                    )
                    self._add_residual(
                        family,
                        {
                            variable: coefficient / self.transverse_scale
                            for variable, coefficient in coefficients.items()
                        },
                        (target[axis] - fixed) / self.transverse_scale,
                        fidelity_weight,
                    )

        bending_data = (
            (
                "bending_uu",
                2,
                0,
                self.transverse_scale / self.longitudinal_scale**3,
            ),
            (
                "bending_uv",
                1,
                1,
                1.0 / (self.longitudinal_scale * self.transverse_scale),
            ),
            (
                "bending_vv",
                0,
                2,
                self.longitudinal_scale / self.transverse_scale**3,
            ),
        )
        for u, u_weight in quadrature_points(U_BASIS):
            for v, v_weight in quadrature_points(V_BASIS):
                quadrature_weight = u_weight * v_weight
                for name, u_order, v_order, physical_scale in bending_data:
                    u_values = U_BASIS.values(u, u_order)
                    v_values = V_BASIS.values(v, v_order)
                    for axis in range(3):
                        fixed, coefficients = self._surface_expression(
                            u_values, v_values, axis
                        )
                        self._add_residual(
                            families[name],
                            coefficients,
                            -fixed,
                            quadrature_weight * physical_scale,
                        )

        handle_scale = self.transverse_scale
        for family_name, handle_name, initial in (
            ("handle_keel", "keel_handle", self.initial_keel_handles),
            ("handle_flare", "flare_handle", self.initial_flare_handles),
        ):
            for u_index, handle_target in enumerate(initial):
                variable = self.variable_index[(handle_name, u_index, 0)]
                self._add_residual(
                    families[family_name],
                    {variable: 1.0 / handle_scale},
                    handle_target / handle_scale,
                    1.0 / U_POLE_COUNT,
                )
        return families

    def _combine_system(
        self, weights: FairingWeights, fixed_bounds: dict[int, float]
    ) -> tuple[Matrix, Vector, tuple[int, ...]]:
        family_weights = {
            "fidelity_lower": weights.fidelity * weights.lower_body,
            "fidelity_bilge": weights.fidelity * weights.bilge_body,
            "fidelity_upper": weights.fidelity * weights.upper_side,
            "bending_uu": weights.bending * weights.uu,
            "bending_uv": weights.bending * weights.uv,
            "bending_vv": weights.bending * weights.vv,
            "handle_keel": weights.keel_handle,
            "handle_flare": weights.flare_handle,
        }
        free = tuple(index for index in range(self.size) if index not in fixed_bounds)
        reduced_index = {original: index for index, original in enumerate(free)}
        size = len(free)
        normal = [[0.0] * size for _ in range(size)]
        right = [0.0] * size
        for family_name, scale in family_weights.items():
            family = self.families[family_name]
            for original_row in free:
                row = reduced_index[original_row]
                adjusted_right = family.right[original_row]
                adjusted_right -= sum(
                    family.normal[original_row][fixed] * value
                    for fixed, value in fixed_bounds.items()
                )
                right[row] += scale * adjusted_right
                for original_column in free:
                    normal[row][reduced_index[original_column]] += (
                        scale * family.normal[original_row][original_column]
                    )
        ridge = 1.0e-12
        for index in range(size):
            normal[index][index] += ridge
        return normal, right, free

    def solve(self, weights: FairingWeights) -> tuple[ControlNet, dict[str, Any]]:
        fixed_bounds: dict[int, float] = {}
        diagnostics: dict[str, float] = {}
        active_set_iterations = 0
        while True:
            normal, right, free = self._combine_system(weights, fixed_bounds)
            reduced, diagnostics = _solve_linear(normal, right)
            solution = [0.0] * self.size
            for variable, value in fixed_bounds.items():
                solution[variable] = value
            for variable, value in zip(free, reduced, strict=True):
                solution[variable] = value
            violating = [
                self.variable_index[(handle, u_index, 0)]
                for handle in ("keel_handle", "flare_handle")
                for u_index in range(U_POLE_COUNT)
                if solution[self.variable_index[(handle, u_index, 0)]]
                < self.minimum_handle
                and self.variable_index[(handle, u_index, 0)] not in fixed_bounds
            ]
            if not violating:
                break
            for variable in violating:
                fixed_bounds[variable] = self.minimum_handle
            active_set_iterations += 1
            if active_set_iterations > 3:
                raise RuntimeError("positive-handle active set did not converge")

        net: list[list[Point3]] = []
        for u_index in range(U_POLE_COUNT):
            column: list[Point3] = []
            for v_index in range(V_POLE_COUNT):
                point = []
                for axis in range(3):
                    fixed, coefficients = self._pole_expression(u_index, v_index, axis)
                    point.append(
                        fixed
                        + sum(
                            coefficient * solution[variable]
                            for variable, coefficient in coefficients.items()
                        )
                    )
                column.append(tuple(point))  # type: ignore[arg-type]
            net.append(column)
        handles = [
            solution[self.variable_index[(handle, u_index, 0)]]
            for handle in ("keel_handle", "flare_handle")
            for u_index in range(U_POLE_COUNT)
        ]
        return tuple(tuple(column) for column in net), {
            "status": "solved",
            "solver": "dense_scaled_partial_pivot_quadratic_least_squares",
            "unknown_count": self.size,
            "active_positive_handle_bounds": len(fixed_bounds),
            "active_set_iterations": active_set_iterations,
            "minimum_handle_m": min(handles),
            **diagnostics,
        }




def _net_to_lists(net: ControlNet) -> list[list[list[float]]]:
    return [[list(point) for point in column] for column in net]


@cache
def _solve_production_problem(serialized_problem: str) -> tuple[
    ControlNet, dict[str, Any]
]:
    payload = json.loads(serialized_problem)
    problem = SurfaceFairingProblem.create(payload["geometry"], payload["side"])
    return problem.solve(PRODUCTION_WEIGHTS)


def fairing_workers(unique_solves: int) -> int:
    """Worker processes for the independent hull-side solves of one build.

    ``HULLFORM_FAIRING_WORKERS`` sets the cap (``1`` keeps every solve in the
    calling process, e.g. when many builds already run side by side). The
    default uses up to four processes, never more than the CPU count.
    """
    raw = os.environ.get("HULLFORM_FAIRING_WORKERS", "").strip()
    if raw:
        try:
            cap = int(raw)
        except ValueError as error:
            raise ValueError("HULLFORM_FAIRING_WORKERS must be a positive integer") from error
        if cap < 1:
            raise ValueError("HULLFORM_FAIRING_WORKERS must be a positive integer")
    else:
        cap = min(4, os.cpu_count() or 1)
    return max(1, min(cap, unique_solves))


_SINGLE_THREAD = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)


def _solve_in_subprocess(serialized_problem: str) -> tuple[ControlNet, dict[str, Any]]:
    completed = subprocess.run(
        [sys.executable, "-m", "hullform.geometry.fairing_worker"],
        input=serialized_problem.encode("utf-8"),
        capture_output=True,
        check=False,
        # One thread per solve process: several solves already share the cores.
        env={**os.environ, **dict.fromkeys(_SINGLE_THREAD, "1")},
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "surface fairing worker failed: "
            + completed.stderr.decode("utf-8", "replace").strip()[-2000:]
        )
    # The worker returns the exact Python floats (pickle round-trips them
    # bitwise), so a parallel solve equals the in-process solve.
    net, diagnostics = pickle.loads(completed.stdout)
    return net, diagnostics


def _solve_unique(
    serialized_problems: list[str],
) -> dict[str, tuple[ControlNet, dict[str, Any]]]:
    """Solve distinct hull-side problems, in parallel when that pays off.

    Each problem is independent and deterministic. Parallel solves run in
    fresh interpreters through ``python -m`` (no ``multiprocessing``, so
    callers need no ``__main__`` guard on spawn platforms).
    """
    pending = [s for s in serialized_problems if s not in _SOLVED]
    workers = fairing_workers(len(pending))
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for problem, solution in zip(
                pending, pool.map(_solve_in_subprocess, pending), strict=True
            ):
                _SOLVED[problem] = solution
    else:
        for problem in pending:
            _SOLVED[problem] = _solve_production_problem(problem)
    return {problem: _SOLVED[problem] for problem in serialized_problems}


_SOLVED: dict[str, tuple[ControlNet, dict[str, Any]]] = {}


def production_surface_payload(hulls: list[dict[str, Any]]) -> dict[str, Any]:
    """Solve the master control net of every resolved hull side.

    Identical local hull sides share one solve; every resolved hull still
    receives its own explicit serialized net.
    """
    if not hulls:
        raise ValueError("surface-aware production solve requires resolved hulls")
    signatures = {
        (str(hull["id"]), side): json.dumps(
            {"geometry": hull["geometry"], "side": side},
            sort_keys=True,
            separators=(",", ":"),
        )
        for hull in hulls
        for side in SIDES
    }
    solutions = _solve_unique(list(dict.fromkeys(signatures.values())))
    serialized_hulls: dict[str, dict[str, Any]] = {}
    for hull in hulls:
        hull_payload: dict[str, Any] = {}
        for side in SIDES:
            net, diagnostics = solutions[signatures[(str(hull["id"]), side)]]
            hull_payload[side] = {
                "poles_m": _net_to_lists(net),
                "solve_diagnostics": diagnostics,
            }
        serialized_hulls[str(hull["id"])] = hull_payload
    return {
        "schema_version": 1,
        "kernel": "surface_aware_variational_v1",
        "solver_location": "host_cpython",
        "construction_api": "OCP.Geom.Geom_BSplineSurface",
        "weights": PRODUCTION_WEIGHTS.to_dict(),
        "topology": {
            "u_degree": U_DEGREE,
            "v_degree": V_DEGREE,
            "u_knots": list(U_KNOTS),
            "v_knots": list(V_KNOTS),
            "u_multiplicities": list(U_MULTIPLICITIES),
            "v_multiplicities": list(V_MULTIPLICITIES),
            "u_poles": U_POLE_COUNT,
            "v_poles": V_POLE_COUNT,
            "semantic_rows": list(SEMANTIC_ROWS),
        },
        "hulls": serialized_hulls,
    }
