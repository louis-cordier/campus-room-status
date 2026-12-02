from datetime import datetime, timezone
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def utc_now_iso() -> str:
    """Return the current UTC timestamp formatted in ISO 8601 with Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class AppException(Exception):
    """Base application exception producing a standardized JSON error response."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class InvalidParameterException(AppException):
    """Raised when query or path parameters are invalid (HTTP 400)."""

    def __init__(self, message: str, code: str = "INVALID_PARAMETERS") -> None:
        super().__init__(status_code=status.HTTP_400_BAD_REQUEST, code=code, message=message)


class RoomNotFoundException(AppException):
    """Raised when a requested room code does not exist (HTTP 404)."""

    def __init__(self, room_code: str) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="ROOM_NOT_FOUND",
            message=f"Room with code '{room_code}' does not exist",
        )


class RateLimitExceededException(AppException):
    """Raised when upstream or API rate limits are exceeded (HTTP 429)."""

    def __init__(self, message: str = "Rate limit exceeded") -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="RATE_LIMIT_EXCEEDED",
            message=message,
        )


class GoogleServiceUnavailableException(AppException):
    """Raised when Google APIs are unavailable and no cached fallback exists (HTTP 503)."""

    def __init__(self, message: str = "Google Workspace service is unavailable") -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="GOOGLE_SERVICE_UNAVAILABLE",
            message=message,
        )


def build_error_payload(code: str, message: str) -> dict:
    """Build the standardized JSON error payload required by the API contract."""
    return {
        "error": {
            "code": code,
            "message": message,
            "timestamp": utc_now_iso(),
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application."""

    @app.exception_handler(AppException)
    async def app_exception_handler(_request: Request, exc: AppException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(exc.code, exc.message),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = "; ".join(
            f"{'.'.join(str(loc) for loc in err.get('loc', []))}: {err.get('msg', 'invalid')}"
            for err in exc.errors()
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=build_error_payload(
                "INVALID_PARAMETERS",
                f"Invalid request parameters: {details}",
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=build_error_payload(
                "INTERNAL_SERVER_ERROR",
                "An unexpected server error occurred",
            ),
        )
