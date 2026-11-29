FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Reuse the project's browser libraries and Chromium, pinned to the locally verified image.
FROM registry.cn-shanghai.aliyuncs.com/zhinian-software/xianyu-backend-web@sha256:20d9e282f822c709da07a21138a3524c95a0b597c84f763e4ca245e74b9e8e79
WORKDIR /app
COPY backend-web/pyproject.toml /tmp/backend.toml
COPY websocket/pyproject.toml /tmp/websocket.toml
COPY scheduler/pyproject.toml /tmp/scheduler.toml
RUN python -c "import tomllib; from pathlib import Path; deps=set(); [deps.update(tomllib.loads(p.read_text())['project']['dependencies']) for p in Path('/tmp').glob('*.toml')]; Path('/tmp/altare-requirements.txt').write_text('\n'.join(sorted(deps)))" \
    && python -m pip install --no-cache-dir -r /tmp/altare-requirements.txt
COPY common/ /app/common/
COPY backend-web/ /app/backend-web/
COPY websocket/ /app/websocket/
COPY scheduler/ /app/scheduler/
COPY launcher/ /app/launcher/
COPY deploy/altare/ /app/deploy/altare/
COPY --from=frontend /build/dist/ /app/frontend/dist/
ENV PORT=9000 APP_DATA_DIR=/data PYTHONUNBUFFERED=1
EXPOSE 9000
HEALTHCHECK --interval=30s --timeout=5s --start-period=300s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9000/health',timeout=3)"
CMD ["python", "deploy/altare/start.py"]
