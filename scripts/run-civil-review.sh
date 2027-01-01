#!/usr/bin/env bash
# Explicit local execution only; does not enable timers or change repositories.
set -euo pipefail
umask 077
: "${LEXAGENT_SOURCE:?Path to reviewed LexAgent checkout}"
: "${LEXVERIFY_SOURCE:?Path to reviewed LexVerify checkout}"
: "${LEXVERIFY_INPUT:?Path to hash-pinned, private Academy snapshot}"
: "${LEXVERIFY_STATE:?New owner-private directory solely for Civil review}"
test -x "$LEXAGENT_SOURCE/.venv/bin/python"
export PYTHONPATH="$LEXAGENT_SOURCE:$LEXVERIFY_SOURCE"
# This subprocess cannot call paid APIs. No live models are wired.
unset GEMINI_API_KEY GOOGLE_API_KEY GOOGLE_APPLICATION_CREDENTIALS OPENAI_API_KEY ANTHROPIC_API_KEY
export LEXAGENT_FREE_TIER_ONLY=true
cd "$LEXAGENT_SOURCE"
exec .venv/bin/python -m lexagent.civil_review_worker --input "$LEXVERIFY_INPUT" --lexverify-data "$LEXVERIFY_SOURCE/data" --state "$LEXVERIFY_STATE" --limit 22 "$@"
