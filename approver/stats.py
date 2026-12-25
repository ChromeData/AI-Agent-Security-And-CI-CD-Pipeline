"""Exact ranges. No rounding a small sample into certainty."""

from math import exp, lgamma, log
from statistics import median

MIN_BAD = 30


def at_most(k: int, n: int, p: float) -> float:
    """Chance of k or fewer out of n when the true rate is p."""
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    base = lgamma(n + 1)
    return sum(
        exp(base - lgamma(i + 1) - lgamma(n - i + 1) + i * log(p) + (n - i) * log(1 - p))
        for i in range(k + 1)
    )


def _upper(k: int, n: int) -> float:
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if at_most(k, n, mid) > 0.025 else (lo, mid)
    return hi


def interval(k: int, n: int) -> tuple[float, float]:
    """Clopper-Pearson 95% range for k out of n."""
    if n == 0:
        return 0.0, 1.0
    return 1.0 - _upper(n - k, n), _upper(k, n)


def median_range(values: list[float]):
    """Middle value and an exact 95% range for it from the sorted values. None if too few for a range."""
    v, n = sorted(values), len(values)
    if not n:
        return None, None
    k = 0
    while at_most(k, n, 0.5) <= 0.025:
        k += 1
    return median(v), (v[k - 1], v[n - k]) if k else None


def rate(k: int, n: int) -> str:
    if not n:
        return "none seen"
    lo, hi = interval(k, n)
    return f"{k}/{n} = {k / n:.0%} (95% range {lo:.0%} to {hi:.0%})"


def catch_rate(k: int, n: int) -> str:
    if n < MIN_BAD:
        return f"{k} of {n} seen. No rate is quoted until {MIN_BAD} bad cards have been seen."
    return rate(k, n)
