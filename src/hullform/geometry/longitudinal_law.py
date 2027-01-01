"""Versioned round-bilge longitudinal intent, shared without importing a CAD runtime.

The central breadth law retains the declared exponent, at constant depth.
Terminal ratios delimit physical regions; terminal fullness controls the
interior breadth of the cubic terminal transition. Frozen kernels are unused.
"""

import math
from itertools import pairwise

CENTRAL_SEGMENTS = 8
MASTER_SOURCE_FULLNESS = 0.65
SOURCE_APPROXIMATION_MM = 0.001
FOREFOOT_TRANSCRIPTION = "homogeneous_bernstein_exact_stem_v2"


def _bernstein_product(a, b):
    n, m = len(a) - 1, len(b) - 1
    return [
        sum(
            math.comb(n, i) * math.comb(m, k - i) * a[i] * b[k - i]
            for i in range(max(0, k - m), min(n, k) + 1)
        )
        / math.comb(n + m, k)
        for k in range(n + m + 1)
    ]


def _scaled_sum(*terms):
    return [
        sum(scale * values[i] for scale, values in terms)
        for i in range(len(terms[0][1]))
    ]


def forefoot_homogeneous(ratio, controls):
    """Compose the unchanged rational law without monomial cancellation.

    q has homogeneous quadratic controls (1-ratio, w, 1) and its
    complement (ratio, 0, 0). Positive cubic breadth controls therefore
    remain positive; its double stem zero is represented exactly.
    Return degree-six denominator, distance-from-stem, breadth and rise
    numerators. Using x = L/2 - run*distance/denominator also preserves the
    exact zero longitudinal stem tangent after floating-point conversion.
    """
    w = math.sqrt(0.5)
    den, nz = [1.0, w, 1.0], [0.0, 0.0, 1.0]
    q, complement = [1 - ratio, w, 1.0], [ratio, 0.0, 0.0]
    den2 = _bernstein_product(den, den)
    weights = _bernstein_product(den2, den)
    a, b, c, e = controls
    breadth = _scaled_sum(
        (a, _bernstein_product(_bernstein_product(complement, complement), complement)),
        (3 * b, _bernstein_product(q, _bernstein_product(complement, complement))),
        (3 * c, _bernstein_product(_bernstein_product(q, q), complement)),
        (e, _bernstein_product(_bernstein_product(q, q), q)),
    )
    return (
        weights,
        _bernstein_product([1.0, 0.0, 0.0], den2),
        breadth,
        _bernstein_product(nz, den2),
    )


def central_jet(xi, fullness):
    """Breadth multiplier and first two derivatives in |2*x/L|."""
    if not 0 <= xi <= 0.5 or not 0.55 <= fullness <= 0.75:
        raise ValueError("central law outside the supported interval")
    w = 1 - xi * xi
    return (
        w**fullness,
        -2 * fullness * xi * w ** (fullness - 1),
        -2 * fullness * w ** (fullness - 1)
        + 4 * fullness * (fullness - 1) * xi * xi * w ** (fullness - 2),
    )


def hermite_controls(start, end, fullness):
    """Quintic Hermite transcription preserving value/first/second derivative."""
    h = end - start
    if h <= 0:
        raise ValueError("central interval must have positive length")
    f, d, dd = central_jet(start, fullness)
    g, e, ee = central_jet(end, fullness)
    return [
        f,
        f + h * d / 5,
        f + 2 * h * d / 5 + h * h * dd / 20,
        g - 2 * h * e / 5 + h * h * ee / 20,
        g - h * e / 5,
        g,
    ]


def evaluate(controls, t):
    """de Casteljau evaluation, including exact endpoint return values."""
    values = list(controls)
    if not values or not 0 <= t <= 1:
        raise ValueError("invalid Bernstein evaluation")
    while len(values) > 1:
        values = [(1 - t) * a + t * b for a, b in pairwise(values)]
    return values[0]


def split_left(controls, t):
    if not 0 < t < 1:
        raise ValueError("terminal split must be interior")
    values, left = list(controls), [controls[0]]
    while len(values) > 1:
        values = [(1 - t) * a + t * b for a, b in pairwise(values)]
        left.append(values[0])
    return left


def terminal_controls(ratio, longitudinal_fullness, terminal_fullness):
    """Join value/tangent and fullness-dependent interior breadth, ending at 0.

    Fullness acts at the interior Bernstein control, not as a direct surface
    exponent. End tangent at the central join is independent of this control.
    """
    if not 0.25 <= ratio <= 0.45 or not 0.8 <= terminal_fullness <= 1.2:
        raise ValueError("terminal law outside the supported interval")
    value, derivative, _ = central_jet(1 - 2 * ratio, longitudinal_fullness)
    retained = 1 - (2 / 3) ** terminal_fullness
    return [value, value + derivative * 2 * ratio / 3, value * retained, 0.0]


def regions(geometry):
    dim = geometry["principal_dimensions"]
    length = float(dim["length"])
    rs, rb = (float(geometry[e]["length_ratio"]) for e in ("stern", "bow"))
    run = float(geometry["terminal_design"]["forefoot"]["run_m"])
    values = (length, rs, rb, run)
    if not all(math.isfinite(v) for v in values) or length <= 0:
        raise ValueError("invalid longitudinal dimensions")
    if not (0.25 <= rs <= 0.45 and 0.25 <= rb <= 0.45 and 0 < run < rb * length):
        raise ValueError("terminal regions incompatible with forefoot")
    return {
        "stern_join_x_m": (-0.5 + rs) * length,
        "bow_join_x_m": (0.5 - rb) * length,
        "central_body_length_m": (1 - rs - rb) * length,
        "forefoot_start_x_m": 0.5 * length - run,
    }
