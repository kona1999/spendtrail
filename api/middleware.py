"""
HTTP middleware — request_id generation, structlog context binding,
security headers, and HTTPS enforcement.
"""

import os
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from structlog.contextvars import bind_contextvars, clear_contextvars

from core.logging import get_logger


log = get_logger("api.access")


def _env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())

        clear_contextvars()
        bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )

        start = time.perf_counter()
        try:
            response: Response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            log.exception("request_failed", duration_ms=round(duration_ms, 2))
            raise

        duration_ms = (time.perf_counter() - start) * 1000
        log.info(
            "request_completed",
            status=response.status_code,
            duration_ms=round(duration_ms, 2),
        )
        response.headers["X-Request-ID"] = request_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Attach standard browser security headers to every response.

    HSTS is only emitted when the request actually came in over HTTPS
    (request.url.scheme == "https"). On Azure App Service / Cloud Run the
    edge proxy terminates TLS and forwards plain HTTP — uvicorn must be
    started with --proxy-headers (or set FORWARDED_ALLOW_IPS=*) so that
    X-Forwarded-Proto is honored and scheme reflects the original request.
    """

    def __init__(self, app):
        super().__init__(app)
        self.hsts_max_age = int(os.getenv("HSTS_MAX_AGE_SECONDS", "31536000"))  # 1 year
        self.hsts_include_subdomains = _env_bool("HSTS_INCLUDE_SUBDOMAINS", True)
        self.hsts_preload = _env_bool("HSTS_PRELOAD", False)

    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)

        # HSTS only when actually over HTTPS — otherwise a browser hitting
        # http://localhost would pin itself to HTTPS forever in dev.
        if request.url.scheme == "https":
            value = f"max-age={self.hsts_max_age}"
            if self.hsts_include_subdomains:
                value += "; includeSubDomains"
            if self.hsts_preload:
                value += "; preload"
            response.headers["Strict-Transport-Security"] = value

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "geolocation=(), microphone=(), camera=()",
        )
        return response


class HTTPSRedirectIfEnabledMiddleware(BaseHTTPMiddleware):
    """
    Redirect http→https with a 301 when ENFORCE_HTTPS=true.

    Off by default because forcing the redirect breaks local dev (uvicorn
    serves plain http). Turn it on in production where you've configured
    your platform to forward X-Forwarded-Proto.

    Health checks are exempted so the platform's TCP probes keep working
    even before TLS is fully provisioned at first deploy.
    """

    EXEMPT_PATHS = {"/health"}

    def __init__(self, app):
        super().__init__(app)
        self.enabled = _env_bool("ENFORCE_HTTPS", False)

    async def dispatch(self, request: Request, call_next):
        if (
            self.enabled
            and request.url.scheme == "http"
            and request.url.path not in self.EXEMPT_PATHS
        ):
            https_url = request.url.replace(scheme="https")
            return RedirectResponse(str(https_url), status_code=301)
        return await call_next(request)
