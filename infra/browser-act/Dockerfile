FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV HOME=/tmp/browser-home \
    XDG_RUNTIME_DIR=/tmp/browser-runtime \
    DISPLAY=:99
RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium xvfb \
    && pip install --no-cache-dir playwright==1.65.3 \
    && useradd --system --uid 10001 browser \
    && install -d -o browser -g browser -m 0750 /run/artemis-browser-act /data/browser-profile \
    && rm -rf /var/lib/apt/lists/*
COPY server.py /app/server.py
COPY entrypoint.sh /app/entrypoint.sh
RUN chmod 0755 /app/entrypoint.sh
ENTRYPOINT ["/app/entrypoint.sh"]
