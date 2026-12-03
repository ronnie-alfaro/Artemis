FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder
WORKDIR /build
COPY --from=ghcr.io/astral-sh/uv:0.13.8@sha256:5cc1805e2426484abca4ad46ea783bab281fdb225fd82d8ce6d66a81254bac85 /uv /bin/uv
COPY pyproject.toml uv.lock ./
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_HTTP_TIMEOUT=90 UV_CONCURRENT_DOWNLOADS=4 uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PATH="/opt/venv/bin:$PATH"
ENV ARTEMIS_EMBEDDING_MODEL_PATH=/opt/models/all-MiniLM-L6-v2
ENV ARTEMIS_EMBEDDINGS_OFFLINE=true
ENV HF_HUB_OFFLINE=1
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN useradd --system --uid 10001 artemis
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
RUN HF_HUB_OFFLINE=0 python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2', device='cpu', revision='1110a243fdf4706b3f48f1d95db1a4f5529b4d41').save('/opt/models/all-MiniLM-L6-v2')"
COPY install_daniela.py /tmp/install_daniela.py
RUN python /tmp/install_daniela.py /opt/models/piper && rm /tmp/install_daniela.py
RUN mkdir -p /data/memory && chown artemis /data/memory
COPY app ./app
RUN chmod -R a+rX /app/app /opt/models
USER artemis
EXPOSE 8000
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
