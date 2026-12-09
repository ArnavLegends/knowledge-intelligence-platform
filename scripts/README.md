# Scripts

## Current tools

- [`start-dev.ps1`](start-dev.ps1) launches local FastAPI and Vite after validating ports and loading the active profile. See the [Windows startup instructions](../docs/deployment.md).
- [`diagnose_gemini_provider.py`](diagnose_gemini_provider.py) makes live provider requests to diagnose generation and embeddings. Use configured credentials and backend imports. Run offline reproducibility checks from [`evaluation/`](../evaluation/) separately.

## Guidelines

- Scripts should be idempotent and safe to re-run where applicable.
- Include usage documentation in script headers or companion README sections.
- Prefer configuration via environment variables over hardcoded values.

## Related Documentation

- [Development Workflow](../docs/Development-Workflow.md)
