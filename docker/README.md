# Container packaging

The [Dockerfile](Dockerfile) builds the React client in a Node stage and copies the production bundle into the Python runtime. FastAPI serves the frontend and API from one origin. Build from the repository root with a Linux-capable Docker engine.

```powershell
docker build -f docker/Dockerfile -t kip:2.0.0 .
```

The image defaults to the `cloud` deployment profile and listens on port `8000` unless `PORT` is set. The [deployment guide](../docs/deployment.md) covers provider configuration, persistent storage and shared-environment settings. The recorded v2.0 acceptance covered the native Windows launch. Docker image and container validation remain open because the acceptance host lacked a reachable Linux daemon. [Current status](../docs/CURRENT_STATUS.md)
