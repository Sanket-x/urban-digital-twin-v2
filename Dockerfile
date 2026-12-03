# Urban Digital Twin: web app (FastAPI + React) with SUMO, in one Linux image.
#
#   docker build -t urban-digital-twin .
#   docker run -p 8000:8000 -v udt-experiments:/app/experiments urban-digital-twin
#
# SUMO comes from the eclipse-sumo wheel in requirements.txt (no system package needed).
# Simulation outputs, the run registry and trained models live in /app/experiments: mount a
# volume there to keep them. Without trained models the forecasting features report "not trained".

# ---- 1. build the React frontend
FROM node:20-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Python runtime
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
# libgomp: OpenMP runtime used by scikit-learn's gradient boosting
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY . .
COPY --from=web /app/frontend/dist ./frontend/dist
RUN useradd --create-home --uid 1000 udt && chown -R udt /app
USER udt
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["python", "cli.py", "serve", "--host", "0.0.0.0", "--port", "8000"]
