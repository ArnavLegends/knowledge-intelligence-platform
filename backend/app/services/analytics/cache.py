"""Memory-limited cache for read-only dataset parsing."""

from collections import OrderedDict
from threading import Lock

from pandas import DataFrame

DatasetKey = tuple[str, str, str]
ParseKey = tuple[DatasetKey, str | None, int, int]
ParsedFrame = tuple[DataFrame, bool, tuple[str, ...]]
_MAX_ENTRIES = 12
_MAX_BYTES = 24 * 1024 * 1024
_MAX_FRAME_BYTES = 4 * 1024 * 1024


class DatasetCache:
    def __init__(self) -> None:
        self._entries: OrderedDict[ParseKey, tuple[ParsedFrame, int]] = OrderedDict()
        self._size = 0
        self._lock = Lock()

    def get(self, key: ParseKey) -> ParsedFrame | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            self._entries.move_to_end(key)
            return entry[0]

    def put(self, key: ParseKey, value: ParsedFrame) -> None:
        size = int(value[0].memory_usage(index=True, deep=True).sum())
        if size > _MAX_FRAME_BYTES:
            return
        with self._lock:
            previous = self._entries.pop(key, None)
            self._size -= previous[1] if previous else 0
            self._entries[key] = (value, size)
            self._size += size
            while len(self._entries) > _MAX_ENTRIES or self._size > _MAX_BYTES:
                _, (_, expired) = self._entries.popitem(last=False)
                self._size -= expired

    def invalidate(self, workspace_id: str, document_id: str) -> None:
        with self._lock:
            for key in tuple(self._entries):
                if key[0][:2] == (workspace_id, document_id):
                    self._size -= self._entries.pop(key)[1]


dataset_cache = DatasetCache()
