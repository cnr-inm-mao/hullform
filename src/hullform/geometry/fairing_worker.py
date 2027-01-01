"""Solve one serialized hull-side fairing problem: JSON on stdin, pickle on stdout.

Used by ``surface_fairing._solve_unique`` to run independent side solves in
parallel processes; the result is bitwise identical to the in-process solve.
"""

from __future__ import annotations

import pickle
import sys

from hullform.geometry.surface_fairing import _solve_production_problem


def main() -> None:
    problem = sys.stdin.buffer.read().decode("utf-8")
    solution = _solve_production_problem(problem)
    sys.stdout.buffer.write(pickle.dumps(solution, protocol=pickle.HIGHEST_PROTOCOL))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
