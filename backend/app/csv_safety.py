_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def spreadsheet_safe(value: object) -> object:
    """Imported case fields and login emails reach CSV exports unfiltered, and
    a spreadsheet runs a cell that starts with one of these as a formula.
    Only text is prefixed: a number such as -2.1 stays a number."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value
