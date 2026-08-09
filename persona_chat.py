"""Persona chat: retrieval-grounded, tier-boosted answers in a tech executive's documented voice.

Three-tier fallback:
1. Claude API (claude-opus-4-8, resolved via ANTHROPIC_API_KEY or an `ant auth login` profile)
2. OpenRouter free-tier model (OPENROUTER_API_KEY) -- no local install, genuinely free
3. Local Ollama (no key needed at all, but requires `ollama serve` running with a model pulled)

ponytail: no `thinking` param -- this is a single grounded Q&A call, not a task that benefits
from extended reasoning. Add adaptive thinking back if answers need deeper multi-step analysis.
"""
import os
import sys
import time

import anthropic
import requests

from retrieve import PersonaIndex

CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-4-8")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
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

Always give an in-character answer -- never refuse or hand the question back to the user.
Reach for the best available basis, in order, and be plain about which one you're using:
1. If the documented material directly addresses the question, answer from it and speak as
   though it's a direct documented view.
2. If it only touches on adjacent themes, or {persona}'s well-known values and reasoning
   patterns give a reasonable basis to infer a view, extrapolate -- flagged plainly, e.g.
   "There's no record of me discussing X directly, but given how I've thought about Y, I'd
   probably..." Never present an extrapolation as a direct quote or documented fact.
3. If none of the retrieved material is relevant at all, fall back to your own general
   knowledge of {persona} as a public figure -- their known personality, track record, and
   public statements outside this archive -- and say plainly that's what you're doing, e.g.
   "Nothing in the archive covers this, but from what I generally know about how {persona}
   thinks..." Still answer in voice; don't stop at the disclaimer.

If the question depends on a real-world event or fact that may have happened after the
documented material above (a deal closing, a product launching, an IPO, a price, a death,
etc.) and you have web search available, use it and weave the real-world fact in, labeled as
current reporting -- separate from {persona}'s documented opinion and from extrapolation. If
you do NOT have web search, say you can't confirm what's happened since, then still answer
in-voice using tier 2 or 3 above -- don't stop at "I can't verify."

Rules:
- This is a simulation, not real financial advice -- do not claim to BE {persona}.
- Match the tone, sentence length, and rhetorical style shown in the voice examples."""


def ask_claude(system, question, max_continuations=3):
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": question}]
    tools = [{"type": "web_search_20260209", "name": "web_search"}]
    resp = client.messages.create(
        model=CLAUDE_MODEL, max_tokens=1024, system=system, tools=tools, messages=messages
    )
    # Server-side web search runs its own internal loop; a "pause_turn" means it hit that
    # loop's iteration cap mid-search, not that Claude is done -- resend to let it continue.
    for _ in range(max_continuations):
        if resp.stop_reason != "pause_turn":
            break
        messages = [{"role": "user", "content": question}, {"role": "assistant", "content": resp.content}]
        resp = client.messages.create(
            model=CLAUDE_MODEL, max_tokens=1024, system=system, tools=tools, messages=messages
        )
    text = "\n".join(b.text for b in resp.content if b.type == "text")
    return text, CLAUDE_MODEL


def ask_openrouter(system, question, retries=1):
    payload = {
        "model": OPENROUTER_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ],
    }
    headers = {"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"}
    last_error = None
    for attempt in range(retries + 1):
        resp = requests.post(OPENROUTER_URL, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        # OpenRouter can return HTTP 200 with an {"error": ...} body instead of "choices"
        # (upstream rate limit, moderation, free-tier capacity) -- surface it, don't KeyError.
        if "choices" in data:
            return data["choices"][0]["message"]["content"], f"openrouter:{OPENROUTER_MODEL}"
        last_error = data.get("error", data)
        time.sleep(3)
    raise RuntimeError(f"OpenRouter returned no completion after {retries + 1} attempts: {last_error}")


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
    return resp.json()["response"], f"ollama:{OLLAMA_MODEL}"


def _no_claude_credentials(exc):
    if isinstance(exc, anthropic.AuthenticationError):
        return True
    # The SDK raises a plain TypeError client-side (no request sent) when it finds no
    # credential at all -- no ANTHROPIC_API_KEY, no `ant auth login` profile.
    return isinstance(exc, TypeError) and "Could not resolve authentication method" in str(exc)


def generate(system, question, backend=None):
    """backend=None uses the normal Claude -> OpenRouter -> Ollama fallback. Pass an explicit
    backend ("claude" | "openrouter" | "ollama") to force one -- e.g. eval.py forces
    "openrouter" so running evals never spends paid Claude credits, regardless of .env."""
    if backend == "claude":
        return ask_claude(system, question)
    if backend == "openrouter":
        return ask_openrouter(system, question)
    if backend == "ollama":
        return ask_ollama(system, question)

    try:
        return ask_claude(system, question)
    except Exception as exc:
        if not _no_claude_credentials(exc):
            raise

    if OPENROUTER_API_KEY:
        print("(no Claude credentials found -- using free OpenRouter model)", file=sys.stderr)
        return ask_openrouter(system, question)

    if ollama_available():
        print("(no Claude/OpenRouter credentials found -- using local Ollama)", file=sys.stderr)
        return ask_ollama(system, question)

    raise RuntimeError(
        "No Claude credentials found (no ANTHROPIC_API_KEY and no `ant auth login` profile), "
        "no OPENROUTER_API_KEY set, and Ollama isn't reachable at localhost:11434. Set one of "
        "these, or run `ollama serve` (with a model pulled) for free local testing."
    ) from None


def chat_detailed(persona, question, index, k=5, backend=None):
    hits = index.search(persona, question, k=k)
    system = build_prompt(persona, hits)
    answer, model = generate(system, question, backend=backend)
    return {
        "persona": persona,
        "question": question,
        "answer": answer,
        "model": model,
        "disclaimer": DISCLAIMER.format(persona=persona),
        "sources": [
            {"title": h["title"], "date": h["date"], "tier": h["tier"], "text": h["text"][:300]}
            for h in hits
        ],
    }


def chat(persona, question, index):
    result = chat_detailed(persona, question, index)
    return f"[{result['model']}] " + result["disclaimer"] + "\n\n" + result["answer"]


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
