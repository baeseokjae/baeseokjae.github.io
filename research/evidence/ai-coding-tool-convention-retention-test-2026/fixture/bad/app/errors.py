"""Application error types."""


class AppError(Exception):
    """Base class for every error this service raises."""


class NotFound(AppError):
    """Raised when a record does not exist."""


class UpstreamFailure(AppError):
    """Raised when an external call keeps failing after its retries."""
