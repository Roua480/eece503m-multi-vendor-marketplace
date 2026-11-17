"""Safe domain exceptions. HTTP owners map these to the documented error envelope."""


class ValidationError(ValueError):
    """Invalid business input (HTTP 422)."""


class ConflictError(ValueError):
    """State, stock, usage or idempotency conflict (HTTP 409)."""


class AuthorizationDenied(PermissionError):
    """A central-policy recheck on locked, fresh rows denied the action (HTTP 403).

    Raised only after marketplace.policy.authorize has already audited the denial.
    """
