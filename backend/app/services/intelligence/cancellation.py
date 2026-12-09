"""Cooperative cancellation between bounded tool and provider operations."""

from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event

from app.core.exceptions import AppException

_stop: ContextVar[Event | None] = ContextVar("intelligence_cancelled", default=None)
_report: ContextVar[Callable[[str], None] | None] = ContextVar(
    "intelligence_progress", default=None
)


@contextmanager
def cancellation_scope(stop: Event, report: Callable[[str], None] | None = None):
    token = _stop.set(stop)
    progress_token = _report.set(report)
    try:
        yield
    finally:
        _stop.reset(token)
        _report.reset(progress_token)


def check_cancelled() -> None:
    stop = _stop.get()
    if stop is not None and stop.is_set():
        raise AppException(
            "The client cancelled the response.", code="cancelled", status_code=499
        )


def progress(phase: str) -> None:
    check_cancelled()
    if report := _report.get():
        report(phase)
