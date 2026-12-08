FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium novnc tigervnc-standalone-server tigervnc-tools websockify \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 browser \
    && install -d -m 0700 -o browser -g browser /data/browser-profile
ENV HOME=/tmp/browser-home DISPLAY=:1 XDG_RUNTIME_DIR=/tmp/browser-runtime
COPY session.py /app/session.py
USER browser
CMD ["python", "/app/session.py"]
