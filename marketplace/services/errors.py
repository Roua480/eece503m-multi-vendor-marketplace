"""Safe domain exceptions. HTTP owners map these to the documented error envelope."""


class ValidationError(ValueError):
    """Invalid business input (HTTP 422)."""


class ConflictError(ValueError):
    """State, stock, usage or idempotency conflict (HTTP 409)."""
