#!/bin/bash
# One-time setup. Run this once after cloning: ./install.sh
set -e

echo "Setting up Persona Chat..."

if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv (Python package manager)..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

echo "Installing dependencies..."
uv sync

echo "Pre-downloading the local embedding model (used to search the archive, ~90MB, one time only)..."
uv run python3 -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')" >/dev/null 2>&1

if [ ! -f .env ]; then
    cp .env.example .env
    echo ""
    echo "Created .env -- open it in any text editor and paste in your Claude API key."
    echo "(Get one at https://console.anthropic.com/settings/keys)"
else
    echo ".env already exists, leaving it as is."
fi

echo ""
echo "Setup complete! Next: add your Claude API key to .env, then run ./run.sh"
