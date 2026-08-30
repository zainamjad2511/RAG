#!/usr/bin/env bash
# Is the self-hosted LLM reachable, and where exactly does it break?
#
# Checks run outermost-inward, so the first FAIL tells you which layer is at
# fault. This matters because the failures look identical from the app: an
# openai.APIConnectionError is raised whether the tailnet is down, the box is
# off, or the server crashed - but the fix is completely different each time.
#
# Usage: ./scripts/check_llm.sh
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; source .env 2>/dev/null; set +a

BASE="${OPENAI_BASE_URL:?OPENAI_BASE_URL not set in .env}"
MODEL="${OPENAI_MODEL:?OPENAI_MODEL not set in .env}"
HOST=$(sed 's|.*://||; s|/.*||' <<<"$BASE")
fail() { echo "  FAIL - $1"; exit 1; }

echo "target: $BASE   model: $MODEL"

echo "[1/5] DNS"
getent hosts "$HOST" >/dev/null \
  || fail "'$HOST' does not resolve. On a tailnet this is usually MagicDNS, not the server: try 'tailscale status', or reconnect with 'tailscale up'."
echo "  ok - $(getent hosts "$HOST" | head -1 | awk '{print $1}')"

echo "[2/5] TCP :443"
timeout 8 bash -c "cat < /dev/null > /dev/tcp/$HOST/443" 2>/dev/null \
  || fail "host resolves but port 443 is closed - the machine is up but the server process isn't listening (or a firewall is blocking)."
echo "  ok"

echo "[3/5] HTTP /models"
code=$(curl -s -m 20 -o /tmp/_llm_models.json -w '%{http_code}' \
  -H "Authorization: Bearer ${OPENAI_API_KEY:-none}" "$BASE/models")
[ "$code" = "200" ] || fail "/models returned HTTP $code (401 = bad/missing OPENAI_API_KEY; 502/503 = proxy up but backend down)."
echo "  ok - serving: $(python3 -c "import json;print(', '.join(m['id'] for m in json.load(open('/tmp/_llm_models.json'))['data'])[:110])" 2>/dev/null)"

echo "[4/5] configured model is loaded"
grep -q "\"$MODEL\"" /tmp/_llm_models.json \
  || fail "'$MODEL' is not in the served list above - OPENAI_MODEL in .env doesn't match what's loaded."
echo "  ok"

echo "[5/5] completion through the app's own provider"
timeout 90 .venv/bin/python -c "
import asyncio, sys
from app.config import get_llm_provider
async def m():
    r = await get_llm_provider().complete('Reply with exactly: OK', system='Be terse.')
    print(f'  ok - replied {r.strip()[:40]!r}')
asyncio.run(m())
" || fail "server answers curl but the app can't reach it - suspect .env loading or the provider branch in app/config.py."

echo
echo "LLM is live."
