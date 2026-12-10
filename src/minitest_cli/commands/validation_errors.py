"""FastAPI's list-shaped 422 ``detail`` as one readable line."""

from typing import Any


def validation_errors(detail: list[Any]) -> str:
    """Where each check failed and why, e.g. ``capabilities: Unknown capabilities: x``."""
    return "; ".join(_one(error) for error in detail)


def _one(error: Any) -> str:
    if not isinstance(error, dict):
        return str(error)
    loc = ".".join(str(part) for part in error.get("loc") or [] if part != "body")
    message = str(error.get("msg") or "").removeprefix("Value error, ")
    return f"{loc}: {message}" if loc else message
