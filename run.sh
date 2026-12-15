#!/usr/bin/env bash
# macOS / Linux launcher (the Windows launcher is run.bat)
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "[1/3] creating .venv ..."; python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
if [ ! -f .venv/.deps_installed ]; then
  echo "[2/3] installing requirements ..."
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  touch .venv/.deps_installed
fi
echo "[3/3] starting the app ..."
python -m streamlit run app.py
