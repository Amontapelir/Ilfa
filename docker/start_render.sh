#!/bin/sh
set -e
export ILFA_ROOT=/app
export ILFA_API_URL="${ILFA_API_URL:-http://127.0.0.1:8000}"
mkdir -p "$ILFA_ROOT/data/sample"
echo "[start] синтетика + сборка базы"
echo "ILFA_ROOT: $ILFA_ROOT"
python scripts/make_sample.py --extra 300
echo "Файлы в sample:"
ls -la "$ILFA_ROOT/data/sample" | head -10
echo "Запуск ilfa demo..."
ilfa demo
echo "[start] API 127.0.0.1:8000, Streamlit 0.0.0.0:${PORT:-10000}"
ilfa serve --host 127.0.0.1 --port 8000 &
exec streamlit run dashboard/app.py \
  --server.port "${PORT:-10000}" --server.address 0.0.0.0 \
  --server.headless true --browser.gatherUsageStats false
