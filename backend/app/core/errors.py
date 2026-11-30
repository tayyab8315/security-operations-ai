"""Shared error types. Errors never carry secrets or sensitive values."""
from __future__ import annotations


class AppError(Exception):
    """Base application error with an HTTP status and a safe public message."""

    status_code: int = 500
    code: str = "app_error"

    def __init__(self, message: str = "Internal error") -> None:
        super().__init__(message)
        self.message = message


class AuthError(AppError):
    status_code = 401
    code = "auth_error"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "permission_denied"


class NotConfiguredError(AppError):
    status_code = 503
    code = "not_configured"
