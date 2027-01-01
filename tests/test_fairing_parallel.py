"""Memoised basis evaluation and parallel side solves are bitwise neutral."""

from __future__ import annotations

import json
import math
from functools import cache
from pathlib import Path

import pytest

from hullform.geometry import surface_fairing as fairing
from hullform.geometry.bspline import quadrature_points
from hullform.geometry.surface_fairing import U_BASIS, V_BASIS
from hullform.io.yaml import load_validated_assembly
from hullform.workflow.build import create_build_request

EXAMPLES = Path(fairing.__file__).resolve().parents[1] / "examples"


def _recursive_values(basis, parameter: float, derivative: int) -> tuple[float, ...]:
    """The pre-1.0.1 recursive Cox-de Boor evaluation, kept as the oracle."""
    lower, upper = basis.domain
    value = min(upper, max(lower, float(parameter)))
    if value == upper:
        value = math.nextafter(upper, lower)
    expanded = basis.expanded_knots

    @cache
    def b(index: int, degree: int) -> float:
        if index < 0 or index + degree + 1 >= len(expanded):
            return 0.0
        if degree == 0:
            return float(expanded[index] <= value < expanded[index + 1])
        result = 0.0
        left = expanded[index + degree] - expanded[index]
        if left > 0.0:
            result += (value - expanded[index]) / left * b(index, degree - 1)
        right = expanded[index + degree + 1] - expanded[index + 1]
        if right > 0.0:
            result += (expanded[index + degree + 1] - value) / right * b(index + 1, degree - 1)
        return result

    @cache
    def d(index: int, degree: int, order: int) -> float:
        if order == 0:
            return b(index, degree)
        if degree == 0 or order > degree:
            return 0.0
        result = 0.0
        left = expanded[index + degree] - expanded[index]
        if left > 0.0:
            result += degree / left * d(index, degree - 1, order - 1)
        right = expanded[index + degree + 1] - expanded[index + 1]
        if right > 0.0:
            result -= degree / right * d(index + 1, degree - 1, order - 1)
        return result

    result = tuple(d(index, basis.degree, derivative) for index in range(basis.pole_count))
    if derivative == 0 and parameter == upper:
        result = (0.0,) * (basis.pole_count - 1) + (1.0,)
    return result


@pytest.mark.parametrize("basis", [U_BASIS, V_BASIS], ids=["u", "v"])
def test_basis_values_match_recursive_oracle_bitwise(basis) -> None:
    lower, upper = basis.domain
    parameters = [lower, upper, *(k for k in basis.knots), *(p for p, _ in quadrature_points(basis))]
    parameters += [lower + (upper - lower) * i / 997.0 for i in range(998)]
    for parameter in parameters:
        for derivative in (0, 1, 2):
            expected = _recursive_values(basis, parameter, derivative)
            first = basis.values(parameter, derivative)
            again = basis.values(parameter, derivative)  # served from the cache
            assert repr(first) == repr(expected) and again is first


def _request(name: str, monkeypatch, workers: str) -> str:
    monkeypatch.setenv("HULLFORM_FAIRING_WORKERS", workers)
    fairing._SOLVED.clear()
    fairing._solve_production_problem.cache_clear()
    request = create_build_request(
        load_validated_assembly(EXAMPLES / f"{name}.yaml"), output_directory=Path("out")
    )
    return json.dumps(request, sort_keys=True)


@pytest.mark.parametrize("name", ["monohull", "trimaran"])
def test_parallel_side_solves_equal_serial_bitwise(name: str, monkeypatch) -> None:
    serial = _request(name, monkeypatch, "1")
    parallel = _request(name, monkeypatch, "4")
    assert parallel == serial


def test_fairing_worker_count(monkeypatch) -> None:
    monkeypatch.setenv("HULLFORM_FAIRING_WORKERS", "3")
    assert fairing.fairing_workers(2) == 2
    assert fairing.fairing_workers(8) == 3
    assert fairing.fairing_workers(0) == 1
    monkeypatch.delenv("HULLFORM_FAIRING_WORKERS")
    assert 1 <= fairing.fairing_workers(8) <= 4
    for bad in ("0", "-2", "two"):
        monkeypatch.setenv("HULLFORM_FAIRING_WORKERS", bad)
        with pytest.raises(ValueError):
            fairing.fairing_workers(2)
