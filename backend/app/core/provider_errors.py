"""Translate upstream errors into stable, sanitized application diagnostics."""

import math
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from app.core.exceptions import (
    AppException,
    EmbeddingProviderError,
    EmbeddingRateLimitError,
    LLMProviderError,
    LLMRateLimitError,
)


def _retry_delay(error: Exception) -> float | None:
    response = getattr(error, "response", None)
    value = getattr(response, "headers", {}).get("Retry-After")
    if value is not None:
        try:
            seconds = float(value)
        except (ValueError, TypeError):
            try:
                seconds = (
                    parsedate_to_datetime(value) - datetime.now(UTC)
                ).total_seconds()
            except (ValueError, TypeError, OverflowError):
                seconds = 0
        if seconds > 0 and math.isfinite(seconds):
            return seconds
    details = getattr(error, "details", None)
    if isinstance(details, list):
        for detail in details:
            delay = detail.get("retryDelay") if isinstance(detail, dict) else None
            if isinstance(delay, str) and delay.endswith("s"):
                try:
                    seconds = float(delay[:-1])
                except ValueError:
                    continue
                if seconds > 0 and math.isfinite(seconds):
                    return seconds
    return None


def provider_error(error: Exception, *, embedding: bool = False) -> AppException:
    kind = EmbeddingProviderError if embedding else LLMProviderError
    label = "Embedding provider" if embedding else "Language model provider"
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    diagnostic = f"{type(error).__name__} {error}".casefold()
    if (
        status == 429
        or "resource_exhausted" in diagnostic
        or "quota" in diagnostic
        or "rate limit" in diagnostic
    ):
        daily = any(
            marker in diagnostic
            for marker in (
                "perday",
                "per_day",
                "per day",
                "daily quota",
                "daily limit",
            )
        )
        message = f"{label} quota or rate limit exceeded. Please wait and try again."
        retry_after = _retry_delay(error)
        if embedding:
            return EmbeddingRateLimitError(
                message,
                retry_after_seconds=retry_after,
                daily=daily,
            )
        return LLMRateLimitError(
            message,
            retry_after_seconds=retry_after,
            code="provider_daily_quota" if daily else None,
        )
    if status in (401, 403) or "authenticationerror" in diagnostic:
        return kind(
            f"{label} credentials need attention.",
            code="provider_authentication_failed",
        )
    if (
        "context length" in diagnostic
        or "context_length" in diagnostic
        or ("token" in diagnostic and "exceed" in diagnostic)
        or "request payload size" in diagnostic
        or "too large" in diagnostic
        or status == 413
    ):
        return kind(
            f"{label} request rejected due to request size or context constraints.",
            code="provider_context_limit",
        )
    if (
        status in (408, 504)
        or "timeout" in diagnostic
        or "deadline_exceeded" in diagnostic
    ):
        return kind(
            f"{label} is temporarily unavailable or timed out. "
            "Please try again shortly.",
            code="provider_timeout",
        )
    if (
        status in (500, 502, 503)
        or "unavailable" in diagnostic
        or "connectionerror" in diagnostic
    ):
        return kind(
            f"{label} is temporarily unavailable or timed out. "
            "Please try again shortly.",
            code="provider_unavailable",
        )
    if status in (400, 422):
        return kind(f"{label} rejected the request.", code="provider_invalid_request")
    return kind(f"{label} request failed.")
