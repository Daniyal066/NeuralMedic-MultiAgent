#!/bin/sh
set -eu

if [ -z "${ADMIN_SESSION_SECRET:-}" ]; then
    ADMIN_SESSION_SECRET="$(node -p "require('node:crypto').randomBytes(32).toString('hex')")"
fi
export ADMIN_SESSION_SECRET NEXT_TELEMETRY_DISABLED=1
exec npm run dev -- --hostname 0.0.0.0
