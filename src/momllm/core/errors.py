"""Errors with plain-English messages. Messages never contain patient content."""


class AppError(Exception):
    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFound(AppError):
    status_code = 404


class NotAllowed(AppError):
    """The request breaks a safety rule, such as summarizing an unreviewed note."""

    status_code = 409


class ModelUnavailable(AppError):
    status_code = 503
