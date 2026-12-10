"""Exception hierarchy."""
from __future__ import annotations


class IFBeamError(Exception):
    """Base class for every error raised by this package."""


class ConnectionFailed(IFBeamError):
    """No configured server could be reached."""


class HTTPError(IFBeamError):
    """The server answered with an HTTP error status."""

    def __init__(self, status: int, url: str, body: str = ""):
        self.status = status
        self.url = url
        self.body = body
        detail = body.strip().splitlines()[0][:200] if body.strip() else ""
        if "<title>" in body:
            detail = "server error page"
        super().__init__(f"HTTP {status} from {url}" + (f": {detail}" if detail else ""))


class BadRequest(HTTPError):
    """HTTP 400, e.g. 'Event must be specified'."""


class NotFound(BadRequest):
    """HTTP 400 'Bundle not found' (the server does not use 404 for this)."""


class ServerError(HTTPError):
    """HTTP 5xx. The IFBeam server also answers 500 for unsupported
    format/time combinations (see docs/API.md section 3.1)."""


class SSOError(IFBeamError):
    """Fermilab SSO login failed or the SSO library is not installed."""
