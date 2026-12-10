"""IFBeamCatalog: read the bundle catalogue from the SSO-protected web app.

Authentication is delegated to ``requests_fermi_sso.FermiSSOSession`` from
Fermi-SSO-AccessLib. The default method is a saved cookie jar
(``~/.fermi_sso.cookies``), which is also the only way to use an
MFA-enrolled account; password, kerberos and yubikey are passed through.

Only GET requests to read-only pages are made. The bundle editor page is
fetched to read a bundle's device list; its form is never submitted.
"""
from __future__ import annotations

import os
import re
import urllib.parse
from typing import Any, List, Optional

from .config import Settings, load_settings
from .errors import HTTPError, SSOError
from .models import BundleDefinition, BundleHistoryEntry, BundleInfo
from . import html_parsers as hp

# The web app files bundles under experiment groups; the Booster Neutrino Beam
# bundles are in group "uBooNe".
GROUP_ALIASES = {"bnb": "uBooNe", "booster": "uBooNe", "microboone": "uBooNe"}


class IFBeamCatalog:
    """Bundle and event catalogue.

    Parameters
    ----------
    settings:
        resolved Settings (``app_url``, ``sso_cookie_file``, ``sso_auth``,
        ``sso_user``, ``timeout``)
    session:
        an already authenticated requests.Session (overrides the SSO setup)
    password:
        for ``sso_auth='password'``; otherwise $FERMI_PASSWORD is used
    """

    def __init__(self, settings: Optional[Settings] = None, session: Any = None,
                 password: Optional[str] = None, **overrides: Any):
        if settings is None:
            settings = load_settings(overrides)
        self.settings = settings
        self.app_url = settings.app_url.rstrip("/")
        self._session = session
        self._password = password
        self.user: Optional[str] = None

    # ----------------------------------------------------------- session
    @property
    def session(self):
        if self._session is None:
            self._session = self._make_session()
        return self._session

    def _make_session(self):
        try:
            from requests_fermi_sso import FermiSSOSession
        except ImportError as exc:
            raise SSOError(
                "the bundle catalogue needs Fermi-SSO-AccessLib (requests_fermi_sso); "
                "install it with: pip install 'fermi-ifbeam-accesslib[sso]'") from exc
        s = self.settings
        kwargs: dict = {}
        cookie = os.path.expanduser(s.sso_cookie_file) if s.sso_cookie_file else None
        if cookie:
            kwargs["cookie_file"] = cookie
        method = (s.sso_auth or "cookie").lower()
        if method == "password":
            user = s.sso_user or os.environ.get("USER", "")
            pw = self._password or os.environ.get("FERMI_PASSWORD")
            if not pw:
                raise SSOError("sso_auth=password needs a password ($FERMI_PASSWORD)")
            kwargs["userpass"] = f"{user}:{pw}"
        elif method == "kerberos":
            kwargs["auth_method"] = "kerberos"
        elif method == "yubikey":
            from fermi_sso_yubikey import YubiKeyCertHop
            kwargs["auth_method"] = "yubikey"
            kwargs["cert_hop"] = YubiKeyCertHop()
        elif method != "cookie":
            raise SSOError(f"unknown sso_auth {method!r} (cookie|password|kerberos|yubikey)")
        elif cookie and not os.path.exists(cookie):
            raise SSOError(f"cookie jar {cookie} does not exist; log in once with "
                           f"fermi-sso-probe -c {cookie} or export a browser cookies.txt")
        return FermiSSOSession(**kwargs)

    def _get(self, path: str, params: Optional[dict] = None) -> str:
        url = f"{self.app_url}/{path.lstrip('/')}"
        r = self.session.get(url, params=params, timeout=self.settings.timeout)
        if r.status_code >= 400:
            raise HTTPError(r.status_code, r.url, r.text)
        if hp.is_login_page(r.text) or "/sso/" in urllib.parse.urlparse(r.url).path:
            raise SSOError(f"SSO login did not complete for {url} (landed on {r.url}); "
                           "refresh the cookie jar or use another sso_auth method")
        user = hp.logged_in_user(r.text)
        if user:
            self.user = user
        return r.text

    # ------------------------------------------------------------ queries
    def whoami(self) -> Optional[str]:
        """Account the web application reports as logged in."""
        self._get("GUI/")
        return self.user

    def list_bundles(self, pattern: Optional[str] = None, group: Optional[str] = None,
                     event: Optional[str] = None) -> List[BundleInfo]:
        """All bundles; optional case-insensitive regex on the name, exact
        group or event filters."""
        rows = hp.parse_bundle_table(self._get("GUI/"))
        if pattern:
            rx = re.compile(pattern, re.I)
            rows = [b for b in rows if rx.search(b.name)]
        if group:
            g = GROUP_ALIASES.get(group.lower(), group).lower()
            rows = [b for b in rows if b.group.lower() == g]
        if event:
            rows = [b for b in rows if b.event == event]
        return rows

    def get_bundle_definition(self, name: str) -> BundleDefinition:
        html = self._get("GUI/edit_bundle", {"b": name})
        d = hp.parse_bundle_definition(html, name)
        if not d.event and not d.devices:
            raise HTTPError(404, f"{self.app_url}/GUI/edit_bundle?b={name}", "bundle not found")
        return d

    def bundle_history(self, name: str) -> List[BundleHistoryEntry]:
        return hp.parse_bundle_history(self._get("GUI/bundle_history", {"name": name}))

    def list_events(self) -> List[str]:
        """Events known to the Data Browser."""
        return hp.parse_event_list(self._get("Browser/"))
