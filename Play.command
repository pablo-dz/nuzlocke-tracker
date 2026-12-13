#!/bin/sh
# Open from Finder or a terminal; no global package installation.
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then
    .venv/bin/python scripts/launch_tracker.py
    result=$?
elif command -v python3 >/dev/null 2>&1; then
    python3 scripts/launch_tracker.py
    result=$?
else
    echo 'Python 3.11 or newer is required. See README.md.'
    result=1
fi
if [ "$result" -ne 0 ]; then
    printf 'Press Enter to close... '
    read -r unused
fi
exit "$result"
