"""Benchmark embedding-only retrieval on labeled synthetic passages.

Run from the repo root with ``backend`` on PYTHONPATH. The optional Gemini
comparison sends only the fixed corpus and queries, in two requests total.
"""

import argparse
import ctypes
import json
import os
import platform
from collections.abc import Iterable
from pathlib import Path
from statistics import mean
from time import perf_counter, process_time

import numpy as np

from app.core.exceptions import EmbeddingProviderError
from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.models import EmbeddingInput, EmbeddingRequest
from app.services.embeddings.providers.local_onnx import (
    MODEL,
    LocalOnnxEmbeddingProvider,
)

DOCUMENTS = {
    "finance": "Staff travel receipts must be submitted within thirty days of return. "
    "Use the reimbursement form and attach an itemized copy of each receipt.",
    "advance": "Employees who need funds before a trip can request a travel advance. "
    "The balance is reconciled after submitting expenses for the trip.",
    "badge": "A lost badge suspends building access. Report the loss to site security, "
    "bring identification, and collect the replacement from the main reception desk.",
    "password": "A forgotten account password can be reset in the employee portal. "
    "Use your verified recovery email, or contact the service desk if locked out.",
    "backups": "Production backups are encrypted and retained for ninety days. "
    "Restoration drills are performed every quarter against a test environment.",
    "privacy": "Personal information exported for audit must be erased after review. "
    "Request approval for sharing a report outside the workspace.",
    "incident": "For serious system outages, notify the incident commander and preserve "
    "diagnostics. Use the status page to keep affected customers informed.",
    "release": "The release owner may revert a faulty rollout to the last stable image. "
    "Record the rollback in the change log and run smoke tests after recovery.",
    "libraries": "Para renovar un libro de la biblioteca, entra en tu cuenta antes de "
    "la fecha de devolución. Los libros reservados por otros lectores no se renuevan.",
    "appointments": "La clínica permite cambiar una cita desde el portal del paciente "
    "o por teléfono. Hay que avisar con un día de antelación.",
    "bicycle": "Pour louer un vélo électrique, utilisez une carte bancaire ou un abonnement. "
    "Déposez le vélo dans une borne de la station à la fin du trajet.",
    "train": "En cas de retard supérieur à une heure, demandez une compensation en ligne. "
    "Joignez le billet de train et le numéro de réservation.",
    "water": "पानी का बिल ऑनलाइन जमा किया जा सकता है। राशि भरने के लिए अपना उपभोक्ता "
    "क्रमांक और पंजीकृत मोबाइल नंबर दर्ज करें।",
    "weather": "बाढ़ की चेतावनी मिलने पर ऊँचे स्थान पर जाएँ। स्थानीय प्रशासन की "
    "सूचना सुनें और पानी में डूबी सड़कों पर वाहन न चलाएँ।",
}

# Both the documents and the queries are fixed synthetic examples.
CASES = (
    ("english", "How long do I have to claim money spent on a trip?", {"finance"}),
    ("english", "Can I receive payment beforehand for work travel?", {"advance"}),
    ("english", "Who will issue a new building pass if I misplaced mine?", {"badge"}),
    (
        "english",
        "How do I regain access when I cannot remember my login?",
        {"password"},
    ),
    (
        "english",
        "How long can we recover a saved copy of the production database?",
        {"backups"},
    ),
    (
        "english",
        "After an audit, what do we do with exported personal information?",
        {"privacy"},
    ),
    (
        "english",
        "Who coordinates a customer-facing service interruption?",
        {"incident"},
    ),
    ("english", "How can we undo deploying a broken build?", {"release"}),
    ("multilingual_same", "¿Puedo prolongar el préstamo de un libro?", {"libraries"}),
    (
        "multilingual_same",
        "¿Cómo puedo reprogramar mi visita al médico?",
        {"appointments"},
    ),
    ("multilingual_same", "Que faire du vélo à la fin de la location ?", {"bicycle"}),
    (
        "multilingual_same",
        "Comment obtenir un remboursement si le train est en retard ?",
        {"train"},
    ),
    ("multilingual_same", "पानी के बिल का भुगतान कैसे करूँ?", {"water"}),
    ("multilingual_same", "बाढ़ आने पर सुरक्षित कहाँ जाना चाहिए?", {"weather"}),
    ("multilingual_cross", "How do I pay my utility charges for water?", {"water"}),
    (
        "multilingual_cross",
        "What is the process for a late railway arrival refund?",
        {"train"},
    ),
    (
        "multilingual_cross",
        "¿Cómo consigo una nueva tarjeta de acceso a la oficina?",
        {"badge"},
    ),
    ("multilingual_cross", "मैं अपने खाते का पासवर्ड कैसे बदल सकता हूँ?", {"password"}),
)


def ranking_metrics(rankings: Iterable[tuple[list[str], set[str]]]) -> dict[str, float]:
    measurements = []
    for ranked, relevant in rankings:
        first = next((i for i, key in enumerate(ranked, 1) if key in relevant), None)
        measurements.append(
            {
                "mrr": 1 / first if first else 0,
                "hit_at_1": bool(first and first <= 1),
                "hit_at_3": bool(first and first <= 3),
                "hit_at_5": bool(first and first <= 5),
                "recall_at_5": len(relevant.intersection(ranked[:5])) / len(relevant),
            }
        )
    return {key: mean(item[key] for item in measurements) for key in measurements[0]}


def _peak_process_ram() -> int | None:
    if os.name != "nt":
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if platform.system() == "Darwin" else peak * 1024

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_uint32),
            ("page_faults", ctypes.c_uint32),
            ("peak_working_set", ctypes.c_size_t),
            *[(f"counter_{index}", ctypes.c_size_t) for index in range(7)],
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    read = ctypes.WinDLL("kernel32", use_last_error=True).K32GetProcessMemoryInfo
    read.argtypes = (
        ctypes.c_void_p,
        ctypes.POINTER(ProcessMemoryCounters),
        ctypes.c_uint32,
    )
    if read(ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb):
        return counters.peak_working_set
    return None


def _timed_embed(provider, inputs, purpose):
    start = perf_counter()
    cpu_start = process_time()
    embeddings = provider.embed(EmbeddingRequest(inputs=inputs, purpose=purpose))
    return embeddings, perf_counter() - start, process_time() - cpu_start


def _vectors(embeddings) -> np.ndarray:
    vectors = np.asarray([item.vector for item in embeddings], dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-12)


def _gemini() -> EmbeddingProvider:
    from google import genai
    from google.genai import types

    from app.core.config import get_settings
    from app.services.embeddings.providers.gemini import GeminiEmbeddingProvider

    settings = get_settings()
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key and settings.embedding_provider == "gemini":
        key = settings.embedding_api_key
    if not key and settings.llm_provider == "gemini":
        key = settings.llm_api_key
    if not key:
        raise SystemExit(
            "A Gemini API key is required for the optional remote comparison."
        )
    options = types.HttpOptions(
        timeout=15000, retry_options=types.HttpRetryOptions(attempts=1)
    )
    client = genai.Client(api_key=key, http_options=options)
    return GeminiEmbeddingProvider(
        "", model="gemini-embedding-2", output_dimensionality=768, client=client
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("local", "gemini"), default="local")
    parser.add_argument(
        "--model-directory", type=Path, default=Path(".data/models/bge-small-en-v1.5")
    )
    parser.add_argument("--threads", type=int, choices=range(1, 17), default=2)
    parser.add_argument(
        "--runs",
        type=int,
        choices=range(1, 101),
        default=12,
        help="Number of warm indexing batches for the local provider.",
    )
    args = parser.parse_args()
    local = args.provider == "local"
    provider = (
        LocalOnnxEmbeddingProvider(str(args.model_directory), MODEL, 384, args.threads)
        if local
        else _gemini()
    )
    documents = [
        EmbeddingInput(source_id=key, text=text) for key, text in DOCUMENTS.items()
    ]
    queries = [
        EmbeddingInput(source_id=str(i), text=question)
        for i, (_, question, _) in enumerate(CASES)
    ]
    try:
        indexed, cold_seconds, cold_cpu = _timed_embed(provider, documents, "document")
        query_vectors, query_times = [], []
        for batch in ([item] for item in queries) if local else [queries]:
            batch_vectors, elapsed, _ = _timed_embed(provider, batch, "query")
            query_vectors.extend(batch_vectors)
            query_times.append(elapsed)
        warm_samples = (
            [
                _timed_embed(provider, documents, "document")[1:]
                for _ in range(args.runs)
            ]
            if local
            else []
        )
    except EmbeddingProviderError as exc:
        raise SystemExit(f"Embedding benchmark failed ({exc.code}).") from None

    similarity = _vectors(query_vectors) @ _vectors(indexed).T
    column_ids = [item.source_id for item in indexed]
    ranked = [
        ([column_ids[i] for i in np.argsort(-scores, kind="stable")], relevant)
        for scores, (_, _, relevant) in zip(similarity, CASES, strict=True)
    ]
    groups = {group for group, _, _ in CASES}
    quality = {
        group: ranking_metrics(
            row for row, case in zip(ranked, CASES, strict=True) if case[0] == group
        )
        for group in sorted(groups)
    }
    stats = {
        "provider": provider.name,
        "model": indexed[0].model,
        "dimensions": indexed[0].dimensions,
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "documents": len(documents),
        "queries": len(queries),
        "quality": {"overall": ranking_metrics(ranked), **quality},
        "first_document_batch_s": cold_seconds,
        "first_document_batch_cpu_s": cold_cpu,
        "peak_process_ram_bytes": _peak_process_ram(),
    }
    if local:
        wall = sum(timing[0] for timing in warm_samples)
        cpu = sum(timing[1] for timing in warm_samples)
        stats.update(
            {
                "cpu_threads": args.threads,
                "warm_indexing_batches": args.runs,
                "warm_documents_per_s": len(documents) * args.runs / wall,
                "warm_process_cpu_percent_one_core": cpu / wall * 100,
                "query_latency_p50_ms": float(np.percentile(query_times, 50) * 1000),
                "query_latency_p95_ms": float(np.percentile(query_times, 95) * 1000),
                "model_storage_bytes": sum(
                    (args.model_directory / name).stat().st_size
                    for name in ("model.onnx", "tokenizer.json")
                ),
            }
        )
    else:
        stats["query_batch_latency_ms"] = query_times[0] * 1000
        stats["remote_document_batch_documents_per_s"] = len(documents) / cold_seconds
    print(json.dumps(stats, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
