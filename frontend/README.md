# Legacy Streamlit client

KIP v2.0 ships its React client from [`frontend-web/`](../frontend-web/). This directory keeps the earlier Streamlit client for existing workflows and records how it connects to the backend. For the v2.0 screen map and frontend contracts, see the [frontend architecture](../docs/Frontend-Architecture.md).

Start FastAPI using the [deployment guide](../docs/deployment.md), then run the legacy client in a second terminal from the repository root with the development dependencies installed.

```powershell
$env:KIP_API_BASE_URL = 'http://127.0.0.1:8000'
.venv\Scripts\python.exe -m streamlit run frontend/app.py
```

Open `http://localhost:8501`. `KIP_API_BASE_URL` defaults to the address shown above. A separately hosted client should receive its backend origin through its hosting configuration. An authorized workspace session requires a workspace ID and its associated credential. See the [API authentication contract](../docs/API-Reference.md) for the current request headers and browser session behavior.
