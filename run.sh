#!/usr/bin/env bash
# Small wrapper so `.venv/bin/python -m assistant.main` always has src/ on path.
# (Workaround: macOS keeps re-setting UF_HIDDEN on .pth files under `.venv/`,
# which Python 3.13 skips, so editable-install path injection doesn't stick.)

set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}"

cmd="${1:-start}"
case "$cmd" in
  start)
    exec "$HERE/.venv/bin/python" -m assistant.main
    ;;
  init)
    exec "$HERE/.venv/bin/python" "$HERE/scripts/init_db.py"
    ;;
  shell)
    exec "$HERE/.venv/bin/python"
    ;;
  -m)
    shift
    exec "$HERE/.venv/bin/python" -m "$@"
    ;;
  *)
    exec "$HERE/.venv/bin/python" "$@"
    ;;
esac
