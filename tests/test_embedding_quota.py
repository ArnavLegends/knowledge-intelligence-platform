"""Quota reservations persist without waiting or exposing workspace activity."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.config import Settings
from app.core.exceptions import EmbeddingRateLimitError
from app.services.embeddings.checkpoints import EmbeddingCheckpoints
from app.services.embeddings.manager import EmbeddingManager
from app.services.embeddings.models import Embedding, EmbeddingInput, EmbeddingRequest
from app.services.embeddings.quota import EmbeddingQuota


def settings_for(tmp_path, **options):
    return Settings(workspace_db_path=str(tmp_path / "quota.db"), **options)


def test_daily_budget_survives_restart_and_reserves_interactive_request(tmp_path):
    settings = settings_for(tmp_path, embedding_requests_per_day=2)
    now = [1_000_000.0]
    first = EmbeddingQuota(settings, clock=lambda: now[0])
    with first.acquire(30, document=True):
        pass
    restarted = EmbeddingQuota(settings, clock=lambda: now[0])
    with (
        pytest.raises(EmbeddingRateLimitError) as bulk,
        restarted.acquire(30, document=True),
    ):
        pytest.fail("The reserved interactive request was consumed by indexing.")
    assert bulk.value.code == "provider_daily_quota"
    assert bulk.value.retry_after_seconds == 86400
    with restarted.acquire(10, document=False):
        pass
    with pytest.raises(EmbeddingRateLimitError), first.acquire(10, document=False):
        pytest.fail("The budget was exceeded.")
    now[0] += 86400
    with first.acquire(10, document=False):
        pass


def test_token_retry_waits_until_enough_reservations_expire(tmp_path):
    settings = settings_for(tmp_path, embedding_tokens_per_minute=100)
    now = [1000.0]
    gate = EmbeddingQuota(settings, clock=lambda: now[0])
    with gate.acquire(30, document=False):
        pass
    now[0] += 5
    with gate.acquire(40, document=False) as usage:
        usage.actual_input_tokens = 50
    with (
        pytest.raises(EmbeddingRateLimitError) as limited,
        EmbeddingQuota(settings, clock=lambda: now[0]).acquire(75, document=False),
    ):
        pytest.fail("The request would exceed the reserved token budget.")
    assert limited.value.retry_after_seconds == 60


def test_shared_project_scope_keeps_one_concurrent_slot_for_queries(tmp_path):
    settings = settings_for(
        tmp_path, embedding_concurrency=2, embedding_quota_project="project-A"
    )
    first = EmbeddingQuota(settings, clock=lambda: 1000.0)
    another = EmbeddingQuota(settings, clock=lambda: 1000.0)
    with first.acquire(30, document=True):
        with (
            pytest.raises(EmbeddingRateLimitError),
            another.acquire(30, document=True, model="other-model"),
        ):
            pytest.fail("Bulk indexing exhausted every shared slot.")
        with another.acquire(10, document=False):
            pass


def test_transacted_minute_admission_and_sanitized_storage(tmp_path):
    settings = settings_for(
        tmp_path,
        embedding_api_key="fake-test-secret",
        embedding_quota_project="project-label",
        embedding_requests_per_minute=1,
    )
    ready = threading.Barrier(2)

    def admit():
        quota = EmbeddingQuota(settings, clock=lambda: 1234.0)
        ready.wait(timeout=5)
        try:
            with quota.acquire(1, document=False):
                return True
        except EmbeddingRateLimitError:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(admit) for _ in range(2)]
        assert sum(result.result(timeout=5) for result in results) == 1
    with sqlite3.connect(settings.workspace_db_path) as connection:
        rows = "\n".join(connection.iterdump())
    assert "fake-test-secret" not in rows
    assert "project-label" not in rows


def test_upstream_quota_cooldown_survives_recreation(tmp_path):
    settings = settings_for(tmp_path)
    now = [1000.0]
    first = EmbeddingQuota(settings, clock=lambda: now[0])
    with pytest.raises(EmbeddingRateLimitError), first.acquire(1, document=False):
        raise EmbeddingRateLimitError(retry_after_seconds=300, daily=True)
    now[0] += 270
    later = EmbeddingQuota(settings, clock=lambda: now[0])
    with (
        pytest.raises(EmbeddingRateLimitError) as limited,
        later.acquire(1, document=True),
    ):
        pytest.fail("The provider cooldown was ignored.")
    assert limited.value.code == "provider_daily_quota"
    assert limited.value.retry_after_seconds == 30


def test_duplicate_batches_use_one_provider_call_and_warm_reuse_needs_none(tmp_path):
    settings = settings_for(tmp_path, embedding_batch_max_inputs=16)

    class Provider:
        name = "fixture"

        def __init__(self):
            self.calls = 0

        def embed(self, request):
            self.calls += 1
            return [
                Embedding(source_id=item.source_id, vector=[1.0], dimensions=1)
                for item in request.inputs
            ]

    request = EmbeddingRequest(
        workspace_id="alpha",
        purpose="document",
        inputs=[
            EmbeddingInput(source_id=str(index), text="A duplicate source passage")
            for index in range(160)
        ],
    )
    baseline_calls = len(request.inputs) // settings.embedding_batch_max_inputs
    cold_provider = Provider()
    embeddings = EmbeddingManager(settings=settings, provider=cold_provider).embed(
        request
    )
    assert [item.source_id for item in embeddings] == [
        str(index) for index in range(160)
    ]
    assert baseline_calls == 10 and cold_provider.calls == 1
    warm_provider = Provider()
    EmbeddingManager(settings=settings, provider=warm_provider).embed(request)
    assert warm_provider.calls == 0


def test_checkpoint_eviction_enforces_payload_ceiling(tmp_path):
    cache = EmbeddingCheckpoints(str(tmp_path / "cache.db"), capacity=10, max_bytes=24)
    older = cache.key("alpha", "model", "older")
    newer = cache.key("alpha", "model", "newer")
    cache.put({older: [1.0, 0.0]})
    assert cache.get([older]) == {older: [1.0, 0.0]}
    cache.put({newer: [0.0, 1.0]})
    assert cache.get([older, newer]) == {newer: [0.0, 1.0]}
