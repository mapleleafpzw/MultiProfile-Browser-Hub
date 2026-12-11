#!/bin/bash
cd "$(dirname "$0")"
if [ -x "runtime_mac/bin/python3" ]; then
    exec "runtime_mac/bin/python3" app_runner.py
elif [ -x ".venv/bin/python3" ]; then
    exec ".venv/bin/python3" app_runner.py
else
    exec python3 app_runner.py
fi
