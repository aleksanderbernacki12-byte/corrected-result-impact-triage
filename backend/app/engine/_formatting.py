def format_value(value: float) -> str:
    """Format a number for a human-readable reason string, without the
    IEEE754 binary-representation noise that raw subtraction can produce
    (e.g. 4.22 - 0.5 == 3.7199999999999998). Display-only: certificate and
    witness fields keep the exact float, this only affects prose."""
    return f"{value:.6g}"
