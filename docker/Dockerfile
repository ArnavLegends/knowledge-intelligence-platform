FROM node:22-bookworm-slim AS frontend
WORKDIR /kip/frontend-web
COPY frontend-web/package.json frontend-web/package-lock.json ./
RUN npm ci
COPY frontend-web/index.html frontend-web/tsconfig.json frontend-web/vite.config.ts ./
COPY frontend-web/src ./src
RUN npm run build

FROM python:3.12-slim
WORKDIR /kip
RUN useradd --create-home kip && chown kip:kip /kip
COPY pyproject.toml README.md LICENSE ./
COPY backend ./backend
RUN python -m pip install --no-cache-dir .
COPY --from=frontend /kip/frontend-web/dist ./frontend-web/dist
ENV PYTHONPATH=/kip/backend PYTHONUNBUFFERED=1 DEPLOYMENT_PROFILE=cloud
USER kip
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
