#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
test -d .venv || python3 -m venv .venv
if [ ! -f .venv/storelens_ready.flag ]; then
  .venv/bin/python -m pip install -r requirements.txt -c constraints-tested.txt
  touch .venv/storelens_ready.flag
fi
printf 'StoreLens local app: http://127.0.0.1:8788\n'
exec .venv/bin/python run.py
