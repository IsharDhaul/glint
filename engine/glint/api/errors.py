"""The §5.5 error model: expected states return `{error: CODE, message, build_id}`."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from glint.api.build import current_build_id
from glint.contracts.api import ErrorCode, ErrorResponse
from glint.core.log import get_logger

log = get_logger(__name__)


class ApiError(Exception):
    def __init__(
        self, status: int, code: ErrorCode, message: str, path: list[str | int] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.path = path


DISCRIMINATOR_TAGS = frozenset({"condition", "group"})  # pydantic union tags, not Screen fields


def not_implemented(worktree: str) -> ApiError:
    return ApiError(501, ErrorCode.NOT_IMPLEMENTED, f"Not implemented yet ({worktree})")


def error_json(request: Request, status: int, body: ErrorResponse) -> JSONResponse:
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        body = ErrorResponse(
            build_id=current_build_id(), error=exc.code, message=exc.message, path=exc.path
        )
        return error_json(request, exc.status, body)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        codes = {404: ErrorCode.NOT_FOUND, 405: ErrorCode.METHOD_NOT_ALLOWED}
        body = ErrorResponse(
            build_id=current_build_id(),
            error=codes.get(exc.status_code, ErrorCode.INVALID_REQUEST),
            message=str(exc.detail),
        )
        return error_json(request, exc.status_code, body)

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        errors: list[dict[str, Any]] = list(exc.errors())
        first: dict[str, Any] = errors[0] if errors else {}
        loc: list[str | int] = [
            p for p in first.get("loc", ()) if p != "body" and p not in DISCRIMINATOR_TAGS
        ]
        is_screen = request.url.path.startswith("/api/screen")
        body = ErrorResponse(
            build_id=current_build_id(),
            error=ErrorCode.INVALID_SCREEN if is_screen else ErrorCode.INVALID_REQUEST,
            message=str(first.get("msg", "invalid request")),
            path=loc,
        )
        return error_json(request, 422, body)

    @app.exception_handler(Exception)
    async def _internal(request: Request, exc: Exception) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        log.exception("unhandled_error", extra={"path": request.url.path})
        body = ErrorResponse(
            build_id=current_build_id(), error=ErrorCode.INTERNAL, message="internal error"
        )
        return error_json(request, 500, body)
