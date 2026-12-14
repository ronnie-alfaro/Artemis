FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && pip install --no-cache-dir playwright==1.65.3 \
    && python -m playwright install --with-deps --only-shell chromium \
    && useradd --system --uid 10001 browser \
    && install -d -o browser -g browser -m 0750 /run/artemis-browser \
    && rm -rf /var/lib/apt/lists/*
COPY server.py /app/server.py
USER browser
CMD ["python", "/app/server.py"]
