"""Sume in lei: stocate ca bani (int) ca sa nu avem erori de virgula mobila."""


def parse_lei(raw):
    """'45,50' / '45.5' / '1 200' -> bani (int). None daca nu e numar valid >= 0."""
    if raw is None:
        return None
    s = str(raw).strip().replace(" ", "").replace(",", ".")
    if not s:
        return None
    try:
        val = float(s)
    except ValueError:
        return None
    if val < 0:
        return None
    return round(val * 100)


def format_lei(bani):
    """bani (int) -> '1 200 lei' / '45,50 lei'. Zecimalele apar doar daca exista."""
    whole, rest = divmod(int(bani or 0), 100)
    s = f"{whole:,}".replace(",", " ")
    return f"{s},{rest:02d} lei" if rest else f"{s} lei"
