#!/usr/bin/env bash
# Run Cat Maous straight from the repository (development / first try).
#   ./run.sh                 run the cat
#   ./run.sh --settings      open the Arabic settings dialog
#   ./run.sh --debug         verbose log
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
export CAT_MAOUS_SKINS="$ROOT/skins"

exec python3 -m catmaous "$@"
