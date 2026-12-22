#!/bin/sh
# Run from the repository root. Never print generated credentials.
set -eu
umask 077
set -C
command -v openssl >/dev/null
{
    for key in POSTGRES OWNER APP API WORKSPACE ADMIN CHAT_SECRET; do
        value=$(openssl rand -hex 32)
        printf 'PILOT_%s=%s\n' "$key" "$value"
    done
} > .env.pilot
echo 'Created .env.pilot. Store a private backup before first use.'
