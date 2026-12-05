"""Web dashboard served from the bot process."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

ROOT = Path(__file__).resolve().parent
DEFAULT_CLIENT_ID = "1573391890227925002"
INVITE_PERMISSIONS = "1099945077846"
MANAGE_GUILD = 1 << 5
ADMINISTRATOR = 1 << 3


def client_id() -> str:
    return os.getenv("DISCORD_CLIENT_ID", DEFAULT_CLIENT_ID).strip() or DEFAULT_CLIENT_ID


def oauth_configured() -> bool:
    return bool(os.getenv("DISCORD_CLIENT_SECRET", "").strip())


def dashboard_url(request: Any | None = None) -> str:
    explicit = os.getenv("DASHBOARD_URL", "").strip().rstrip("/")
    if explicit:
        return explicit
    if request is not None:
        return str(request.base_url).rstrip("/")
    port = os.getenv("PORT", "8080")
    return f"http://127.0.0.1:{port}"


def https_only() -> bool:
    return dashboard_url().startswith("https://")


class CacheControlMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif path.startswith("/") and response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=120"
        return response


def create_app(bot: Any | None = None) -> FastAPI:
    from dashboard.routes import register_routes, is_ajax

    secret = os.getenv("SESSION_SECRET", "").strip() or secrets.token_hex(32)
    app = FastAPI(title="Fun bot dashboard", docs_url=None, redoc_url=None)
    app.add_middleware(
        SessionMiddleware,
        secret_key=secret,
        session_cookie="funbot_session",
        same_site="lax",
        https_only=https_only(),
        max_age=60 * 60 * 24 * 7,
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(CacheControlMiddleware)
    app.state.bot = bot
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
    register_routes(app)

    @app.exception_handler(403)
    async def http_403_handler(request, exc):
        if is_ajax(request):
            return JSONResponse({"ok": False, "message": str(exc.detail) or "Forbidden.", "redirect": None}, status_code=403)
        return JSONResponse({"ok": False, "message": str(exc.detail) or "Forbidden."}, status_code=403)

    @app.exception_handler(404)
    async def http_404_handler(request, exc):
        if is_ajax(request):
            return JSONResponse({"ok": False, "message": "Page not found.", "redirect": None}, status_code=404)
        return JSONResponse({"ok": False, "message": "Page not found."}, status_code=404)

    return app
