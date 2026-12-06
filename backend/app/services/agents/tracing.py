"""Sanitized execution trace collector."""

from __future__ import annotations

from app.services.agents.models import TraceEvent


class TraceCollector:
    """Collects bounded, sanitized, serializable trace events."""

    def __init__(self, max_events: int = 50) -> None:
        self._max_events = max_events
        self._events: list[TraceEvent] = []

    def record(
        self,
        step: int,
        state: str,
        event: str,
        detail: str = "",
        duration_ms: float | None = None,
        result_count: int | None = None,
    ) -> None:
        if len(self._events) >= self._max_events:
            return
        safe_detail = detail[:300]
        self._events.append(
            TraceEvent(
                step=step,
                state=state,
                event=event,
                detail=safe_detail,
                duration_ms=round(duration_ms, 2) if duration_ms is not None else None,
                result_count=result_count,
            )
        )

    @property
    def events(self) -> list[TraceEvent]:
        return list(self._events)

