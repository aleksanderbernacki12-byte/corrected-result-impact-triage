import math


def all_finite(*values: float) -> bool:
    """False if any value is NaN or +/-Infinity. A corrected domain or
    original input that isn't finite can't be compared against a rule's
    bands/threshold in any meaningful way - see Gate 30 adversarial tests."""
    return all(math.isfinite(value) for value in values)
