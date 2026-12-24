import logging

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import auth, holidays
from app.admin import router as admin_router
from app.ai import llm
from app.ai import router as ai_router
from app.attendance import router as attendance_router
from app.config import get_settings
from app.dashboard import router as dashboard_router
from app.employees import router as employees_router
from app.errors import install_handlers
from app.leave import router as leave_router

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(
    title="Northwind HRMS",
    description="Employees, attendance, leave and an AI policy assistant / resume screener for Northwind Labs.",
    version="1.0.0",
)
install_handlers(app)


@app.exception_handler(llm.AIError)
async def _ai_error(_: Request, exc: llm.AIError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "ai_error": True})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json", "/api/ai/documents")):
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.get("/health", include_in_schema=False)
def health():
    """No database call: a sleeping or slow database must not fail the host's health check."""
    return {"status": "ok"}


for r in (auth.router, employees_router.router, leave_router.router, holidays.router, attendance_router.router,
          dashboard_router.router, ai_router.router, admin_router.router):
    app.include_router(r)


# Built React app, served by the same container: one URL, no CORS.
_static = get_settings().static_dir
if (_static / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    candidate = (_static / path).resolve()
    if path and candidate.is_file() and _static.resolve() in candidate.parents:
        return FileResponse(candidate)
    index = _static / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Frontend not built. Run `npm run build` in frontend/, or open /docs for the API."})
