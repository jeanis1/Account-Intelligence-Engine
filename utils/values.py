def filled(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None and v != ""}


def empty(v) -> bool:
    return v is None or v == ""
