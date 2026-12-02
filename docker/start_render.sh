#!/bin/sh
set -e
export ILFA_ROOT="${ILFA_ROOT:-/tmp/ilfa}"
mkdir -p "$ILFA_ROOT/data"
echo "[start] синтетика + сборка базы"
python scripts/make_sample.py --extra 300
ilfa demo
echo "[start] API 127.0.0.1:8000, Streamlit 0.0.0.0:${PORT:-10000}"
ilfa serve --host 127.0.0.1 --port 8000 &
exec streamlit run dashboard/app.py \
  --server.port "${PORT:-10000}" --server.address 0.0.0.0 \
  --server.headless true --browser.gatherUsageStats false