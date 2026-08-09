"""Flask API + static host for the Double Helix persona chat frontend.

ponytail: same-origin static files + API in one process -- no CORS config, no separate
dev server, no build step for the frontend.
"""
import json
from collections import Counter

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory

load_dotenv()

from persona_chat import chat_detailed
from retrieve import PersonaIndex

FEATURED_PERSONAS = [
    "Mark Zuckerberg",
    "Elon Musk",
    "Warren Buffett",
    "Steve Jobs",
    "Satya Nadella",
    "Bill Gates",
    "Sundar Pichai",
    "Sam Altman",
    "Tim Cook",
    "Jeff Bezos",
    "Sergey Brin",
]
SOURCE_FILES = ["techemails.jsonl", "persona_augment.jsonl", "transcripts.jsonl"]

app = Flask(__name__, static_folder="static", static_url_path="")
_index = None  # lazy-loaded: avoids paying model-load cost just to import this module


def get_index():
    global _index
    if _index is None:
        _index = PersonaIndex()
    return _index


def persona_stats():
    docs, words = Counter(), Counter()
    for path in SOURCE_FILES:
        for line in open(path):
            row = json.loads(line)
            for tag in row["tags"]:
                docs[tag] += 1
                words[tag] += row["word_count"]

    stats = {}
    for p in FEATURED_PERSONAS:
        d, w = docs.get(p, 0), words.get(p, 0)
        if d < 10 or w < 5000:
            verdict = "thin-file"
        elif d <= 20:
            verdict = "open-case"
        else:
            verdict = "full-dossier"
        stats[p] = {"docs": d, "words": w, "verdict": verdict}
    return stats


@app.get("/")
def home():
    return send_from_directory("static", "index.html")


@app.get("/api/personas")
def personas():
    return jsonify(persona_stats())


@app.post("/api/chat")
def chat_endpoint():
    data = request.get_json(force=True, silent=True) or {}
    persona = data.get("persona", "")
    question = data.get("question", "").strip()
    if persona not in FEATURED_PERSONAS:
        return jsonify({"error": f"unknown persona: {persona}"}), 400
    if not question:
        return jsonify({"error": "question is required"}), 400
    try:
        result = chat_detailed(persona, question, get_index())
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify(result)


def _selfcheck():
    stats = persona_stats()
    assert set(stats) == set(FEATURED_PERSONAS)
    assert all(s["verdict"] in ("thin-file", "open-case", "full-dossier") for s in stats.values())


if __name__ == "__main__":
    _selfcheck()
    app.run(port=5050, threaded=True)
