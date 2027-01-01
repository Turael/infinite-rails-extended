#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 backend/web_build.py
exec python3 backend/gleisplan.py "$@"
