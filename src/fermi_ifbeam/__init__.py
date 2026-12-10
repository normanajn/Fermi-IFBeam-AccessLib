"""Fermi-IFBeam-AccessLib: client library for the Fermilab IFBeam data server.

Public entry points::

    from fermi_ifbeam import IFBeamClient, IFBeamCatalog, BeamFolder, load_settings

The data API (device, bundle and event queries, collector status) needs no
authentication. The bundle catalogue lives in the SSO-protected web
application and is reached through IFBeamCatalog, which uses
requests_fermi_sso.FermiSSOSession.
"""
from ._version import __version__
from .config import Settings, load_settings
from .errors import (IFBeamError, HTTPError, NotFound, BadRequest,
                     ServerError, ConnectionFailed, SSOError)
from .models import (Measurement, LastEvent, BundleInfo, BundleDefinition,
                     BundleHistoryEntry, CollectorHeartbeat)
from .timeutil import parse_time, format_time
from .client import IFBeamClient
from .catalog import IFBeamCatalog
from .beamfolder import BeamFolder, BeamFolderScanner

__all__ = [
    "__version__", "Settings", "load_settings",
    "IFBeamError", "HTTPError", "NotFound", "BadRequest", "ServerError",
    "ConnectionFailed", "SSOError",
    "Measurement", "LastEvent", "BundleInfo", "BundleDefinition",
    "BundleHistoryEntry", "CollectorHeartbeat",
    "parse_time", "format_time",
    "IFBeamClient", "IFBeamCatalog", "BeamFolder", "BeamFolderScanner",
]
