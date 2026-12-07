"""Diagnostic script for Gemini provider availability, generation, and embeddings."""

from __future__ import annotations

import os
import sys

from app.core.config import get_settings
from app.services.embeddings.manager import EmbeddingManager
from app.services.embeddings.models import EmbeddingInput, EmbeddingRequest


def main() -> int:
    settings = get_settings()
    api_key = settings.llm_api_key or os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        print("DIAGNOSTIC BLOCKED: No Gemini API key configured in environment.")
        return 2

    try:
        from google import genai
    except ImportError:
        print("DIAGNOSTIC FAILED: google-genai SDK not installed.")
        return 1

    client = genai.Client(api_key=api_key)
    model_name = settings.llm_model
    if not model_name.startswith("gemini"):
        model_name = "gemini-3.5-flash-lite"

    try:
        resp = client.models.generate_content(model=model_name, contents="Reply: OK")
        print(f"Generation ({model_name}): PASS -> {resp.text.strip()[:40]}")
    except Exception as exc:
        print(f"Generation ({model_name}): FAIL -> {type(exc).__name__}")
        return 1

    try:
        embeddings = EmbeddingManager(settings=settings).embed(
            EmbeddingRequest(
                inputs=[EmbeddingInput(source_id="probe", text="diagnostic probe")]
            )
        )
        dims = len(embeddings[0].vector)
        if dims != settings.embedding_dimensions:
            print(
                "Embedding dimension mismatch: "
                f"configured {settings.embedding_dimensions}, received {dims}."
            )
            return 1
        print(f"Embedding ({settings.embedding_model}): PASS -> dims={dims}")
    except Exception as exc:
        print(f"Embedding ({settings.embedding_model}): FAIL -> {type(exc).__name__}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
