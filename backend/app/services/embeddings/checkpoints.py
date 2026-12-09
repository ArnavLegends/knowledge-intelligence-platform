"""Bounded embedding checkpoints scoped to a workspace and vector identity."""

import hashlib
import math
import sqlite3
import struct
import time
from contextlib import closing


class EmbeddingCheckpoints:
    def __init__(self, database: str, capacity: int, max_bytes: int) -> None:
        self._database = database
        self._capacity = capacity
        self._max_bytes = max_bytes

    @staticmethod
    def key(workspace: str, identity: str, text: str) -> bytes:
        digest = hashlib.sha256()
        for value in (workspace, identity, text):
            encoded = value.encode()
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
        return digest.digest()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._database, timeout=1.0)

    def get(self, keys: list[bytes]) -> dict[bytes, list[float]]:
        if not keys or not self._capacity or not self._max_bytes:
            return {}
        result = {}
        try:
            with closing(self._connect()) as connection:
                for offset in range(0, len(keys), 400):
                    batch = keys[offset : offset + 400]
                    placeholders = ",".join("?" for _ in batch)
                    rows = connection.execute(
                        "SELECT key, vector FROM embedding_checkpoints "
                        f"WHERE key IN ({placeholders})",
                        batch,
                    )
                    for key, raw in rows:
                        result[key] = [
                            value for (value,) in struct.iter_unpack("<d", raw)
                        ]
        except (sqlite3.Error, struct.error):
            return {}
        return result

    def put(self, vectors: dict[bytes, list[float]]) -> None:
        if not vectors or not self._capacity or not self._max_bytes:
            return
        timestamp = time.time_ns()
        rows = [
            (key, timestamp, struct.pack(f"<{len(vector)}d", *vector))
            for key, vector in vectors.items()
            if vector
            and len(vector) <= min(4096, self._max_bytes // 8)
            and all(map(math.isfinite, vector))
        ]
        try:
            with closing(self._connect()) as connection, connection:
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS embedding_checkpoints "
                    "(key BLOB PRIMARY KEY, created_at INTEGER NOT NULL, "
                    "vector BLOB NOT NULL)"
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS idx_embedding_checkpoints_created "
                    "ON embedding_checkpoints (created_at)"
                )
                connection.executemany(
                    "INSERT OR REPLACE INTO embedding_checkpoints VALUES (?, ?, ?)",
                    rows,
                )
                connection.execute(
                    """DELETE FROM embedding_checkpoints WHERE key IN (
                           SELECT key FROM (
                               SELECT key, ROW_NUMBER() OVER by_age AS position,
                                      SUM(LENGTH(vector)) OVER by_age AS payload_bytes
                               FROM embedding_checkpoints
                               WINDOW by_age AS (ORDER BY created_at DESC,key DESC
                                                 ROWS UNBOUNDED PRECEDING)
                           ) WHERE position>? OR payload_bytes>?
                       )""",
                    (self._capacity, self._max_bytes),
                )
        except sqlite3.Error:
            # Saving a reusable optimization must not invalidate the provider result.
            return
