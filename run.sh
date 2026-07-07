#!/bin/bash
# Starts the app and opens it in your browser. Run this any time: ./run.sh
set -e
export PATH="$HOME/.local/bin:$PATH"

if ! grep -q "^ANTHROPIC_API_KEY=sk-ant-" .env 2>/dev/null; then
    echo "Note: no Claude API key found in .env yet -- edit .env and add your key."
    echo "(Without one, answers fall back to a local Ollama model if you have it running.)"
fi

(
  until curl -s -o /dev/null http://127.0.0.1:5050/; do sleep 0.3; done
  open http://127.0.0.1:5050
) &
uv run server.py
