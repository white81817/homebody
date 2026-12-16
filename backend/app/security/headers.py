"""Security response headers for the API and the SPA (React + three.js).

The SPA build has no inline scripts and loads nothing from third-party origins;
three.js uses blob: URLs for GLBs fetched with the edit token and for textures.
``style-src 'unsafe-inline'`` is kept for React/inline style attributes only.
Checkout forms POST to the payment provider's hosted page (form-action).
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import Request

from ..billing.payments import ECPayProvider, PayuniProvider

PAYMENT_ORIGINS = sorted(
    {
        f"{urlsplit(u).scheme}://{urlsplit(u).netloc}"
        for u in (*PayuniProvider.URLS.values(), *ECPayProvider.URLS.values())
    }
)

SPA_CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self' blob: data:",
        "media-src 'self' blob:",
        "worker-src 'self' blob:",
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
        "form-action 'self' " + " ".join(PAYMENT_ORIGINS),
    ]
)
# Swagger UI (development only; disabled in production) loads from jsDelivr with an inline bootstrap.
DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "frame-ancestors 'none'"
)
PERMISSIONS_POLICY = (
    "camera=(self), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), "
    "hid=(), midi=(), display-capture=(), interest-cohort=()"
)


def apply(request: Request, headers, *, hsts_max_age: int) -> None:
    path = request.url.path
    docs = path in ("/api/docs", "/api/docs/oauth2-redirect")
    headers.setdefault("Content-Security-Policy", DOCS_CSP if docs else SPA_CSP)
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("Referrer-Policy", "no-referrer")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
    headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if path.startswith("/api/"):
        headers.setdefault("Cache-Control", "no-store")
    if request.url.scheme == "https" and hsts_max_age > 0:
        headers.setdefault("Strict-Transport-Security", f"max-age={hsts_max_age}; includeSubDomains")
