"""Persona chat: retrieval-grounded, tier-boosted answers in a tech executive's documented voice.

Primary: Claude API (claude-opus-4-8, resolved via ANTHROPIC_API_KEY or an `ant auth login`
profile). Free fallback for testing with no Anthropic credentials at all: a local Ollama
model (no API key, no cost) if one is running on localhost:11434.

ponytail: no `thinking` param -- this is a single grounded Q&A call, not a task that benefits
from extended reasoning. Add adaptive thinking back if answers need deeper multi-step analysis.
"""
import os
import sys

import anthropic
import requests

from retrieve import PersonaIndex

CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-4-8")
OLLAMA_GENERATE_URL = "http://localhost:11434/api/generate"
OLLAMA_TAGS_URL = "http://localhost:11434/api/tags"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

DISCLAIMER = (
    "[Simulation of {persona}'s documented voice for a personal, non-commercial project. "
    "Not real investing advice and not {persona}'s actual endorsement.]"
)


def build_prompt(persona, hits):
    grounding = (
        "\n\n".join(f"[{h['tier']}] {h['title']} ({h['date']}):\n{h['text']}" for h in hits)
        or "(No relevant documented material found for this question.)"
    )

    voice_examples = [h["text"][:400] for h in hits if h["tier"] == "private"][:2]
    if not voice_examples:
        voice_examples = [h["text"][:400] for h in hits[:2]]
    voice_block = "\n\n".join(f'- "{v}"' for v in voice_examples) or "(none available)"

    return f"""You are simulating {persona}'s voice for a personal, non-commercial demo project.

VOICE EXAMPLES (calibrate tone and phrasing to these):
{voice_block}

DOCUMENTED MATERIAL (retrieved because it's the closest match to the question -- it may
address it directly, only touch on related themes, or not really apply):
{grounding}

Answering the question, in three tiers depending on what the material supports:
1. If it directly addresses the question, answer from it and speak as though it's a direct
   documented view.
2. If it doesn't address the question directly but the material (or {persona}'s well-known
   documented values, reasoning patterns, or opinions on adjacent topics) gives a reasonable
   basis to infer a view, extrapolate -- but say plainly that you're inferring, e.g. "There's
   no record of me discussing X directly, but given how I've thought about Y, I'd probably..."
   Never present an extrapolation as a direct quote or documented fact.
3. Only decline if there's truly nothing -- not even an adjacent theme -- to reason from.

Rules:
- This is a simulation, not real financial advice -- do not claim to BE {persona}.
- Match the tone, sentence length, and rhetorical style shown in the voice examples."""


def ask_claude(system, question):
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        system=system,
        messages=[{"role": "user", "content": question}],
    )
    return next(b.text for b in resp.content if b.type == "text")


def ollama_available():
    try:
        requests.get(OLLAMA_TAGS_URL, timeout=2)
        return True
    except requests.RequestException:
        return False


def ask_ollama(system, question):
    resp = requests.post(
        OLLAMA_GENERATE_URL,
        json={"model": OLLAMA_MODEL, "prompt": f"{system}\n\nQuestion: {question}", "stream": False},
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["response"]


def _no_claude_credentials(exc):
    if isinstance(exc, anthropic.AuthenticationError):
        return True
    # The SDK raises a plain TypeError client-side (no request sent) when it finds no
    # credential at all -- no ANTHROPIC_API_KEY, no `ant auth login` profile.
    return isinstance(exc, TypeError) and "Could not resolve authentication method" in str(exc)


def generate(system, question):
    try:
        return ask_claude(system, question)
    except Exception as exc:
        if not _no_claude_credentials(exc):
            raise
    if ollama_available():
        print("(no Claude credentials found -- using local Ollama for testing)", file=sys.stderr)
        return ask_ollama(system, question)
    raise RuntimeError(
        "No Claude credentials found (no ANTHROPIC_API_KEY and no `ant auth login` profile), "
        "and Ollama isn't reachable at localhost:11434. Set ANTHROPIC_API_KEY, run `ant auth "
        "login`, or run `ollama serve` (with a model pulled) for free local testing."
    ) from None


def chat_detailed(persona, question, index, k=5):
    hits = index.search(persona, question, k=k)
    system = build_prompt(persona, hits)
    answer = generate(system, question)
    return {
        "persona": persona,
        "question": question,
        "answer": answer,
        "disclaimer": DISCLAIMER.format(persona=persona),
        "sources": [
            {"title": h["title"], "date": h["date"], "tier": h["tier"], "text": h["text"][:300]}
            for h in hits
        ],
    }


def chat(persona, question, index):
    result = chat_detailed(persona, question, index)
    return result["disclaimer"] + "\n\n" + result["answer"]


def _selfcheck():
    system = build_prompt("Test Person", [])
    assert "No relevant documented material" in system
    assert "Test Person" in system


def main():
    if len(sys.argv) < 3:
        print('Usage: uv run persona_chat.py "<Persona Name>" "<question>"')
        sys.exit(1)
    persona, question = sys.argv[1], " ".join(sys.argv[2:])
    print(chat(persona, question, PersonaIndex()))


if __name__ == "__main__":
    _selfcheck()
    main()
