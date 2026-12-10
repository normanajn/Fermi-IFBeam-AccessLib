"""Optional response cache (SQLAlchemy; SQLite by default, Postgres by URL).

Only responses for intervals that ended at least ``min_age`` seconds ago are
stored, so a cached entry never hides data that was still arriving. Entries
are keyed on the request path plus its sorted, fully resolved parameters
(times are already epoch seconds by then), and the body is stored
zlib-compressed.

Enable with ``cache_enabled: true`` (config), ``IFBEAM_CACHE=1`` or
``--cache``. Requires ``pip install 'fermi-ifbeam-accesslib[cache]'``.
For Postgres use ``cache_url: postgresql+psycopg2://user@host/db``.
"""
from __future__ import annotations

import hashlib
import os
import time
import zlib
from typing import Mapping, Optional

from .errors import IFBeamError


def _expand_sqlite_url(url: str) -> str:
    prefix = "sqlite:///"
    if url.startswith(prefix):
        path = os.path.expanduser(url[len(prefix):])
        if path and path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        return prefix + path
    return url


def cache_key(path: str, params: Mapping[str, str]) -> str:
    canon = path + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
    return hashlib.sha256(canon.encode()).hexdigest()


class ResponseCache:
    def __init__(self, url: str, min_age: float = 600.0):
        try:
            import sqlalchemy as sa
        except ImportError as exc:  # pragma: no cover
            raise IFBeamError("the cache needs SQLAlchemy: pip install "
                              "'fermi-ifbeam-accesslib[cache]'") from exc
        self.sa = sa
        self.url = _expand_sqlite_url(url)
        self.min_age = min_age
        self.engine = sa.create_engine(self.url, future=True)
        self.meta = sa.MetaData()
        self.table = sa.Table(
            "ifbeam_response_cache", self.meta,
            sa.Column("key", sa.String(64), primary_key=True),
            sa.Column("request", sa.Text, nullable=False),
            sa.Column("t1", sa.Float, nullable=False),
            sa.Column("stored_at", sa.Float, nullable=False),
            sa.Column("body", sa.LargeBinary, nullable=False),
        )
        self.meta.create_all(self.engine)
        self.hits = 0
        self.misses = 0

    def cacheable(self, t1: Optional[float]) -> bool:
        return t1 is not None and t1 < time.time() - self.min_age

    def get(self, path: str, params: Mapping[str, str]) -> Optional[str]:
        key = cache_key(path, params)
        with self.engine.connect() as conn:
            row = conn.execute(self.sa.select(self.table.c.body)
                               .where(self.table.c.key == key)).first()
        if row is None:
            self.misses += 1
            return None
        self.hits += 1
        return zlib.decompress(row[0]).decode("utf-8")

    def put(self, path: str, params: Mapping[str, str], t1: float, body: str) -> None:
        key = cache_key(path, params)
        request = path + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
        blob = zlib.compress(body.encode("utf-8"), 6)
        with self.engine.begin() as conn:
            conn.execute(self.table.delete().where(self.table.c.key == key))
            conn.execute(self.table.insert().values(key=key, request=request, t1=t1,
                                                    stored_at=time.time(), body=blob))

    def stats(self) -> dict:
        sa = self.sa
        with self.engine.connect() as conn:
            n, size = conn.execute(sa.select(sa.func.count(), sa.func.sum(sa.func.length(self.table.c.body)))).one()
        return {"url": self.url, "entries": int(n or 0), "compressed_bytes": int(size or 0),
                "session_hits": self.hits, "session_misses": self.misses}

    def clear(self) -> int:
        with self.engine.begin() as conn:
            return conn.execute(self.table.delete()).rowcount or 0
