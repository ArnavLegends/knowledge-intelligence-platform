"""Durable provider quotas and concurrency leases shared across local processes."""

import hashlib
import json
import logging
import math
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from app.core.config import Settings
from app.core.exceptions import EmbeddingProviderError, EmbeddingRateLimitError

logger = logging.getLogger(__name__)
_MINUTE = 60
_DAY = 86400
_SCHEMA = """
CREATE TABLE IF NOT EXISTS embedding_quota_usage (
    scope BLOB NOT NULL, bucket INTEGER NOT NULL, requests INTEGER NOT NULL,
    tokens INTEGER NOT NULL, PRIMARY KEY(scope, bucket)
);
CREATE INDEX IF NOT EXISTS embedding_quota_usage_by_age
    ON embedding_quota_usage(bucket);
CREATE TABLE IF NOT EXISTS embedding_quota_leases (
    id TEXT PRIMARY KEY, account BLOB NOT NULL, document INTEGER NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS embedding_quota_leases_by_account
    ON embedding_quota_leases(account);
CREATE TABLE IF NOT EXISTS embedding_quota_cooldowns (
    scope BLOB PRIMARY KEY, blocked_until REAL NOT NULL, daily INTEGER NOT NULL
);
"""


def estimate_input_tokens(text: str) -> int:
    """Reserve conservatively from UTF-8 bytes until provider counts are available."""
    return max(1, len(text.encode("utf-8")))


def _scope(*parts: str) -> bytes:
    return hashlib.sha256(json.dumps(parts).encode("utf-8")).digest()


def _request_budget(limit: int, document: bool) -> int:
    return limit - int(document and limit > 1)


def _wait_for_budget(
    rows: list[tuple[int, int, int]],
    column: int,
    limit: int,
    requested: int,
    window: int,
    now: float,
) -> float:
    if not limit:
        return 0
    excess = sum(row[column] for row in rows) + requested - limit
    if excess <= 0:
        return 0
    for row in rows:
        excess -= row[column]
        if excess <= 0:
            return row[0] + window - now
    return float(window)


@dataclass
class QuotaUsage:
    """Optional provider-reported input count available at completion."""

    actual_input_tokens: int | None = None


class EmbeddingQuota:
    """Make an immediate admission decision before any provider request."""

    def __init__(
        self,
        settings: Settings,
        *,
        provider: str | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._settings = settings
        self._provider = (provider or settings.embedding_provider).strip().casefold()
        self._project = settings.embedding_quota_project.strip()
        self._account = _scope(self._provider, self._project)
        self._clock = clock or time.time
        self._database = settings.workspace_db_path
        self._schema_ready = False

    def token_budget(self, document: bool) -> int:
        limit = self._settings.embedding_tokens_per_minute
        if document and limit > 1:
            return limit - max(1, limit // 10)
        return limit

    @contextmanager
    def _connect(self):
        if not self._schema_ready:
            Path(self._database).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._database, timeout=0.1)) as db, db:
            if not self._schema_ready:
                db.executescript(_SCHEMA)
                self._schema_ready = True
            db.execute("BEGIN IMMEDIATE")
            yield db

    def _reserve(self, scope: bytes, tokens: int, document: bool) -> tuple[str, int]:
        now = self._clock()
        # Round timestamps up so a reservation cannot expire before a full window.
        bucket = math.ceil(now)
        slot = uuid4().hex
        with self._connect() as db:
            cooldown = db.execute(
                "SELECT blocked_until,daily FROM embedding_quota_cooldowns "
                "WHERE scope=?",
                (scope,),
            ).fetchone()
            if cooldown and cooldown[0] > now:
                raise EmbeddingRateLimitError(
                    retry_after_seconds=cooldown[0] - now,
                    daily=bool(cooldown[1]),
                )
            self._check_usage(db, scope, tokens, document, now)
            db.execute("DELETE FROM embedding_quota_leases WHERE expires_at<=?", (now,))
            active, indexing = db.execute(
                "SELECT COUNT(*),COALESCE(SUM(document),0) FROM embedding_quota_leases "
                "WHERE account=?",
                (self._account,),
            ).fetchone()
            concurrency = self._settings.embedding_concurrency
            if active >= concurrency or (document and indexing >= concurrency - 1):
                raise EmbeddingRateLimitError(
                    "The embedding workers are busy. Retry shortly.",
                    retry_after_seconds=1,
                )
            db.execute(
                "INSERT INTO embedding_quota_leases VALUES (?,?,?,?)",
                (
                    slot,
                    self._account,
                    document,
                    now + max(60, 2 * self._settings.embedding_timeout_seconds),
                ),
            )
            db.execute(
                """INSERT INTO embedding_quota_usage VALUES (?,?,1,?)
                   ON CONFLICT(scope,bucket) DO UPDATE
                   SET requests=requests+1,tokens=tokens+excluded.tokens""",
                (scope, bucket, tokens),
            )
            db.execute(
                "DELETE FROM embedding_quota_usage WHERE bucket<=?", (now - _DAY,)
            )
            db.execute(
                "DELETE FROM embedding_quota_cooldowns WHERE blocked_until<=?", (now,)
            )
        return slot, bucket

    def _check_usage(
        self, db, scope: bytes, tokens: int, document: bool, now: float
    ) -> None:
        rpm = _request_budget(self._settings.embedding_requests_per_minute, document)
        rpd = _request_budget(self._settings.embedding_requests_per_day, document)
        tpm = self.token_budget(document)
        if tpm and tokens > tpm:
            raise EmbeddingProviderError(
                "This request exceeds the configured embedding token budget.",
                code="provider_context_limit",
            )
        if not (rpm or rpd or tpm):
            return
        # Retrieve one compact row per second, only for the longest applicable window.
        rows = db.execute(
            """SELECT bucket,requests,tokens FROM embedding_quota_usage
               WHERE scope=? AND bucket>? ORDER BY bucket""",
            (scope, now - (_DAY if rpd else _MINUTE)),
        ).fetchall()
        minute_rows = [row for row in rows if row[0] > now - _MINUTE]
        day_wait = _wait_for_budget(rows, 1, rpd, 1, _DAY, now)
        minute_wait = max(
            _wait_for_budget(minute_rows, 1, rpm, 1, _MINUTE, now),
            _wait_for_budget(minute_rows, 2, tpm, tokens, _MINUTE, now),
        )
        if day_wait or minute_wait:
            raise EmbeddingRateLimitError(
                "The configured daily embedding budget was reached."
                if day_wait
                else "The configured minute embedding budget was reached.",
                retry_after_seconds=max(day_wait, minute_wait),
                daily=bool(day_wait),
            )

    def _finish(
        self,
        scope: bytes,
        slot: str,
        bucket: int,
        estimated: int,
        actual: int | None,
        throttle: EmbeddingRateLimitError | None,
    ) -> None:
        try:
            with self._connect() as db:
                if type(actual) is int and actual >= 0 and actual != estimated:
                    db.execute(
                        """UPDATE embedding_quota_usage SET tokens=tokens+?
                           WHERE scope=? AND bucket=?""",
                        (actual - estimated, scope, bucket),
                    )
                if throttle:
                    daily = throttle.code == "provider_daily_quota"
                    wait = throttle.retry_after_seconds
                    if wait is None or not math.isfinite(wait) or wait <= 0:
                        wait = 6 * 3600 if daily else 15
                    db.execute(
                        """INSERT INTO embedding_quota_cooldowns VALUES (?,?,?)
                           ON CONFLICT(scope) DO UPDATE
                           SET blocked_until=excluded.blocked_until,daily=excluded.daily
                           WHERE excluded.blocked_until>blocked_until""",
                        (scope, self._clock() + wait, daily),
                    )
                db.execute("DELETE FROM embedding_quota_leases WHERE id=?", (slot,))
        except (OSError, sqlite3.Error):
            # The original reservation survives and an abandoned lease expires.
            logger.warning("Could not reconcile an embedding quota reservation.")

    @contextmanager
    def acquire(self, tokens: int, document: bool, *, model: str | None = None):
        model = (model or self._settings.embedding_model).strip()
        if self._provider == "gemini":
            model = model.removeprefix("models/")
        scope = _scope(self._provider, self._project, model)
        try:
            slot, bucket = self._reserve(scope, tokens, document)
        except (OSError, sqlite3.Error) as exc:
            raise EmbeddingRateLimitError(
                "The embedding quota ledger is busy. Retry shortly.",
                retry_after_seconds=1,
            ) from exc
        usage = QuotaUsage()
        throttle = None
        try:
            yield usage
        except EmbeddingRateLimitError as exc:
            throttle = exc
            raise
        finally:
            self._finish(
                scope, slot, bucket, tokens, usage.actual_input_tokens, throttle
            )
