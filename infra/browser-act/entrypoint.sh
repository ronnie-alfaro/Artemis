#!/bin/sh
set -eu
mkdir -p /run/artemis-browser-act /tmp/browser-home /tmp/browser-runtime /data/browser-profile
chown browser:browser /run/artemis-browser-act /tmp/browser-home /tmp/browser-runtime
chown browser:browser /data/browser-profile
chmod 0750 /run/artemis-browser-act /tmp/browser-home /tmp/browser-runtime
exec runuser -u browser -- python /app/server.py
