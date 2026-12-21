#!/bin/sh
# Full comparison: the three behaviours in parallel, 4 sessions each. ~5-10 min.
cd "$(dirname "$0")/.." || exit 1
MODELS="${MODELS:-gemini-4-live gemini-3.1-flash-live-preview}"
for b in right_item spelled_email stock_count; do
  uv run python -m evals.run --models $MODELS --behavior $b --reps "${REPS:-4}" --concurrency 4 &
done
wait
uv run python -m evals.report
