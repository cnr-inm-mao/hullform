"""Deterministic non-rational B-spline basis and tensor-surface evaluation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise

Point3 = tuple[float, float, float]
ControlNet = tuple[tuple[Point3, ...], ...]


def _vector_sum(terms: list[tuple[float, Point3]]) -> Point3:
    return tuple(
        sum(weight * point[axis] for weight, point in terms) for axis in range(3)
    )  # type: ignore[return-value]


@dataclass(frozen=True, slots=True)
class BSplineBasis:
    """A clamped or unclamped scalar B-spline basis on an expanded knot vector."""

    degree: int
    knots: tuple[float, ...]
    multiplicities: tuple[int, ...]

    def __post_init__(self) -> None:
        if self.degree < 0:
            raise ValueError("B-spline degree must be non-negative")
        if len(self.knots) != len(self.multiplicities) or len(self.knots) < 2:
            raise ValueError(
                "knots and multiplicities must have equal non-trivial size"
            )
        if any(right <= left for left, right in pairwise(self.knots)):
            raise ValueError("unique B-spline knots must be strictly increasing")
        if any(value <= 0 for value in self.multiplicities):
            raise ValueError("B-spline multiplicities must be positive")
        if self.pole_count <= self.degree:
            raise ValueError("B-spline topology has too few poles for its degree")

    @property
    def expanded_knots(self) -> tuple[float, ...]:
        return tuple(
            knot
            for knot, multiplicity in zip(self.knots, self.multiplicities, strict=True)
            for _ in range(multiplicity)
        )

    @property
    def pole_count(self) -> int:
        return sum(self.multiplicities) - self.degree - 1

    @property
    def domain(self) -> tuple[float, float]:
        expanded = self.expanded_knots
        return expanded[self.degree], expanded[-self.degree - 1]

    @property
    def greville_abscissae(self) -> tuple[float, ...]:
        expanded = self.expanded_knots
        if self.degree == 0:
            return tuple(
                0.5 * (expanded[index] + expanded[index + 1])
                for index in range(self.pole_count)
            )
        return tuple(
            sum(expanded[index + 1 : index + self.degree + 1]) / self.degree
            for index in range(self.pole_count)
        )

    def values(self, parameter: float, derivative: int = 0) -> tuple[float, ...]:
        """Evaluate all basis functions or their first/second derivatives.

        The basis is a pure function of the topology and the parameter, so the
        result is memoised; cached and fresh evaluations are bitwise identical.
        """
        if derivative < 0 or derivative > 2:
            raise ValueError("only B-spline derivatives 0, 1, and 2 are supported")
        expanded, pole_count, lower, upper = _topology(
            self.degree, self.knots, self.multiplicities
        )
        if parameter < lower - 1.0e-14 or parameter > upper + 1.0e-14:
            raise ValueError(
                f"parameter {parameter!r} lies outside [{lower!r}, {upper!r}]"
            )
        return _basis_values(
            self.degree, expanded, pole_count, lower, upper,
            float(parameter), parameter == upper, derivative,
        )


@lru_cache(maxsize=256)
def _topology(
    degree: int, knots: tuple[float, ...], multiplicities: tuple[int, ...]
) -> tuple[tuple[float, ...], int, float, float]:
    expanded = tuple(
        knot
        for knot, multiplicity in zip(knots, multiplicities, strict=True)
        for _ in range(multiplicity)
    )
    return expanded, sum(multiplicities) - degree - 1, expanded[degree], expanded[-degree - 1]


@lru_cache(maxsize=1 << 16)
def _basis_values(
    degree: int,
    expanded: tuple[float, ...],
    pole_count: int,
    lower: float,
    upper: float,
    parameter: float,
    at_upper: bool,
    derivative: int,
) -> tuple[float, ...]:
    value = min(upper, max(lower, parameter))
    if value == upper:
        value = math.nextafter(upper, lower)
    size = len(expanded)
    # Bottom-up Cox-de Boor table. Each entry repeats the arithmetic of the
    # recursive definition term by term, so the values are bitwise unchanged.
    table: list[list[float]] = [
        [
            float(expanded[index] <= value < expanded[index + 1])
            for index in range(size - 1)
        ]
    ]
    for level in range(1, degree + 1):
        lower_row = table[-1]
        row: list[float] = []
        for index in range(size - level - 1):
            result = 0.0
            left = expanded[index + level] - expanded[index]
            if left > 0.0:
                result += (value - expanded[index]) / left * lower_row[index]
            right = expanded[index + level + 1] - expanded[index + 1]
            if right > 0.0:
                result += (
                    (expanded[index + level + 1] - value)
                    / right
                    * lower_row[index + 1]
                )
            row.append(result)
        table.append(row)

    def basis(index: int, level: int) -> float:
        if index < 0 or index + level + 1 >= size:
            return 0.0
        return table[level][index]

    def differentiated(index: int, level: int, order: int) -> float:
        if order == 0:
            return basis(index, level)
        if level == 0 or order > level:
            return 0.0
        result = 0.0
        left = expanded[index + level] - expanded[index]
        if left > 0.0:
            result += level / left * differentiated(index, level - 1, order - 1)
        right = expanded[index + level + 1] - expanded[index + 1]
        if right > 0.0:
            result -= (
                level / right * differentiated(index + 1, level - 1, order - 1)
            )
        return result

    result = tuple(
        differentiated(index, degree, derivative) for index in range(pole_count)
    )
    if derivative == 0 and at_upper:
        result = (0.0,) * (pole_count - 1) + (1.0,)
    return result


@dataclass(frozen=True, slots=True)
class TensorBSplineSurface:
    """A non-rational tensor-product B-spline surface in physical coordinates."""

    u_basis: BSplineBasis
    v_basis: BSplineBasis
    poles: ControlNet

    def __post_init__(self) -> None:
        if len(self.poles) != self.u_basis.pole_count:
            raise ValueError("control net U pole count does not match its basis")
        if any(len(column) != self.v_basis.pole_count for column in self.poles):
            raise ValueError("control net V pole count does not match its basis")
        if any(
            len(point) != 3 or not all(math.isfinite(value) for value in point)
            for column in self.poles
            for point in column
        ):
            raise ValueError("control net must contain finite three-dimensional poles")

    def derivative(
        self, u: float, v: float, u_order: int = 0, v_order: int = 0
    ) -> Point3:
        if u_order + v_order > 2:
            raise ValueError(
                "surface derivatives above total order two are unsupported"
            )
        u_values = self.u_basis.values(u, u_order)
        v_values = self.v_basis.values(v, v_order)
        return _vector_sum(
            [
                (u_weight * v_weight, self.poles[u_index][v_index])
                for u_index, u_weight in enumerate(u_values)
                if u_weight != 0.0
                for v_index, v_weight in enumerate(v_values)
                if v_weight != 0.0
            ]
        )

    def point(self, u: float, v: float) -> Point3:
        return self.derivative(u, v)

    def derivatives(self, u: float, v: float) -> dict[str, Point3]:
        return {
            "point": self.derivative(u, v),
            "u": self.derivative(u, v, 1, 0),
            "v": self.derivative(u, v, 0, 1),
            "uu": self.derivative(u, v, 2, 0),
            "uv": self.derivative(u, v, 1, 1),
            "vv": self.derivative(u, v, 0, 2),
        }


GAUSS_LEGENDRE_5: tuple[tuple[float, float], ...] = (
    (-0.9061798459386640, 0.2369268850561891),
    (-0.5384693101056831, 0.4786286704993665),
    (0.0, 0.5688888888888889),
    (0.5384693101056831, 0.4786286704993665),
    (0.9061798459386640, 0.2369268850561891),
)


def quadrature_points(basis: BSplineBasis) -> tuple[tuple[float, float], ...]:
    """Return deterministic five-point Gauss quadrature over every knot span."""
    result: list[tuple[float, float]] = []
    lower_domain, upper_domain = basis.domain
    for left, right in pairwise(basis.knots):
        left = max(left, lower_domain)
        right = min(right, upper_domain)
        if right <= left:
            continue
        midpoint = 0.5 * (left + right)
        half_width = 0.5 * (right - left)
        result.extend(
            (midpoint + half_width * node, half_width * weight)
            for node, weight in GAUSS_LEGENDRE_5
        )
    return tuple(result)
