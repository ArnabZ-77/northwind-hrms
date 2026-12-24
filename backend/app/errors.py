"""Error types with plain-language messages, and the handlers that turn them
into JSON responses of the form {"detail": "...", "errors": [...]}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

NO_ACCESS = "You do not have access to this record."


class AppError(Exception):
    status_code = 400

    def __init__(self, message: str, status_code: int | None = None, field: str | None = None):
        super().__init__(message)
        self.message = message
        self.field = field
        if status_code is not None:
            self.status_code = status_code


class BadRequest(AppError):
    status_code = 400


class Unauthorized(AppError):
    status_code = 401


class Forbidden(AppError):
    """Used both for "not yours" and "does not exist", so IDs cannot be probed."""

    status_code = 403

    def __init__(self, message: str = NO_ACCESS):
        super().__init__(message)


class NotFound(AppError):
    status_code = 404


class Conflict(AppError):
    status_code = 409


class ServiceUnavailable(AppError):
    status_code = 503


def _field_name(loc) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path")]
    return ".".join(parts) or "request"


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        body = {"detail": exc.message}
        if exc.field:
            body["field"] = exc.field
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        errors = []
        for err in exc.errors():
            field = _field_name(err.get("loc", ()))
            msg = err.get("msg", "is invalid")
            if err.get("type") == "extra_forbidden":
                msg = "This field cannot be changed here"
            msg = msg.removeprefix("Value error, ")
            errors.append({"field": field, "message": msg})
        summary = "; ".join(f"{e['field']}: {e['message']}" for e in errors) or "Invalid input"
        return JSONResponse(status_code=422, content={"detail": summary, "errors": errors})
