"""Shared fixtures: recorded server responses and a fake HTTP session."""
from __future__ import annotations

import os
import sys
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
FIX = ROOT / "tests" / "fixtures"


def fixture_text(name: str) -> str:
    return (FIX / name).read_text()


class FakeResponse:
    def __init__(self, status: int, text: str, url: str):
        self.status_code = status
        self.text = text
        self.url = url
        self.encoding = "utf-8"
        self.headers = {}

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        import json
        return json.loads(self.text)


class FakeSession:
    """requests.Session stand-in. ``routes`` is a list of
    (predicate(base, path, params) -> bool, status, body-or-callable)."""

    def __init__(self, routes=None):
        self.routes = list(routes or [])
        self.calls = []
        self.headers = {}

    def add(self, pred, status, body):
        self.routes.append((pred, status, body))

    def get(self, url, params=None, timeout=None):
        params = {k: str(v) for k, v in (params or {}).items()}
        self.calls.append((url, params))
        parsed = urllib.parse.urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        path = parsed.path.split("/ifbeam/", 1)[-1]
        for pred, status, body in self.routes:
            if pred(base, path, params):
                if isinstance(status, Exception):
                    raise status
                text = body(base, path, params) if callable(body) else body
                return FakeResponse(status, text, url + "?" + urllib.parse.urlencode(params))
        return FakeResponse(404, "no fake route", url)


@pytest.fixture
def fake():
    return FakeSession()


@pytest.fixture
def settings(tmp_path):
    from fermi_ifbeam.config import load_settings
    (tmp_path / "none.yaml").write_text("{}\n")
    return load_settings({"urls": ["https://a.test/ifbeam", "https://b.test/ifbeam"],
                          "status_urls": ["https://s1.test/ifbeam", "https://s2.test/ifbeam"],
                          "retries": 1, "retry_backoff": 0.0, "use_native": False,
                          "cache_enabled": False},
                         config_file=str(tmp_path / "none.yaml"), use_env_file=False, environ={})


@pytest.fixture
def client(fake, settings):
    from fermi_ifbeam.client import IFBeamClient
    return IFBeamClient(settings, session=fake)


live = pytest.mark.skipif(os.environ.get("IFBEAM_LIVE") != "1", reason="set IFBEAM_LIVE=1")
sso = pytest.mark.skipif(os.environ.get("IFBEAM_SSO") != "1", reason="set IFBEAM_SSO=1")
