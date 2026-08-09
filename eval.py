"""Evaluation harness -- the "how good is the chatbot" question, made trackable.

Two eval types, mirroring how labs actually do this ("eval-driven development"):
  1. Retrieval checks -- fast, deterministic, no LLM cost. Does the expected source show
     up in top-k for a known query? Catches regressions in embedding/tier-boost logic.
  2. Generation checks -- LLM-as-judge. A fixed question set gets graded against a rubric
     (groundedness, voice fidelity, whether it actually answered vs punted). Reruns save a
     timestamped report and diff against the previous run, so a data/prompt change has a
     before/after number instead of a vibe.

Run: `uv run eval.py`. Reports land in eval_results/.
"""
import glob
import json
import os
import re
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

from persona_chat import chat_detailed, generate
from retrieve import PersonaIndex

RESULTS_DIR = "eval_results"

# Free by default -- evals run repeatedly during iteration, so default to the free OpenRouter
# model for both the answers under test and the judge, regardless of a Claude key in .env.
# Override with EVAL_BACKEND=claude if you deliberately want to eval Claude-quality output.
EVAL_BACKEND = os.environ.get("EVAL_BACKEND", "openrouter")

# (persona, query, expected_slug_substring or None if "anything retrieved" is enough)
RETRIEVAL_CASES = [
    ("Warren Buffett", "How do you think about risk when investing?", "buffett-letter"),
    ("Elon Musk", "What do you think about SpaceX going public?", None),
    ("Sundar Pichai", "What was your childhood like?", "lex"),
    ("Satya Nadella", "How do you think about AGI?", "dwarkesh"),
    ("Bill Gates", "What do you think about AI in education?", None),
    ("Mark Zuckerberg", "What do you think about Elon Musk?", None),
]

# Deliberately mixes: directly-covered questions, adjacent-only (should extrapolate), and
# thin-file personas (should still answer, never dead-end refuse).
GENERATION_CASES = [
    ("Warren Buffett", "How do you think about risk when investing?"),
    ("Elon Musk", "What do you think about the IPO of SpaceX?"),
    ("Mark Zuckerberg", "What do you think about competing with OpenAI?"),
    ("Bill Gates", "What's your take on nuclear fusion startups?"),
    ("Sundar Pichai", "What was it like growing up in India?"),
    ("Satya Nadella", "How is Microsoft preparing for AGI?"),
    ("Steve Jobs", "What's your view on stock buybacks?"),
]

JUDGE_SYSTEM = """You are grading a persona chatbot's answer for a project that simulates tech \
executives' voices, grounded in retrieved real documents (private emails, public letters, \
podcast transcripts). Score the ANSWER on these criteria, each 1-5 (5 = best):

- grounded: claims are either directly supported by RETRIEVED SOURCES, or clearly labeled as \
  extrapolation/general-knowledge inference. 1 = states something as documented fact with no \
  support and no label.
- voice: sounds like a specific person talking, not a generic AI assistant.
- answered: did it actually attempt an answer, or just punt/refuse? 5 = fully answered, \
  1 = dead-end refusal with no in-character attempt.

Respond with ONLY a JSON object, no other text or markdown fences: \
{"grounded": N, "voice": N, "answered": N, "note": "one sentence on the main issue, if any"}"""


def check_retrieval(index):
    print("Retrieval checks")
    results = []
    for persona, query, expect in RETRIEVAL_CASES:
        hits = index.search(persona, query, k=5)
        passed = bool(hits) and (expect is None or any(expect in h["slug"] for h in hits))
        top = hits[0]["slug"] if hits else "NOTHING RETRIEVED"
        results.append({"persona": persona, "query": query, "pass": passed, "top_slug": top})
        print(f"  {'✓' if passed else '✗'} {persona}: {query!r} -> {top}")
    return results


def judge_answer(persona, question, answer, sources):
    sources_text = (
        "\n".join(f"[{s['tier']}] {s['title']}: {s['text'][:200]}" for s in sources)
        or "(none retrieved)"
    )
    prompt = f"PERSONA: {persona}\nQUESTION: {question}\n\nRETRIEVED SOURCES:\n{sources_text}\n\nANSWER:\n{answer}"
    raw, _ = generate(JUDGE_SYSTEM, prompt, backend=EVAL_BACKEND)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return {"grounded": 0, "voice": 0, "answered": 0, "note": f"judge output unparseable: {raw[:200]}"}
    try:
        return json.loads(match.group())
    except json.JSONDecodeError:
        return {"grounded": 0, "voice": 0, "answered": 0, "note": f"judge output invalid JSON: {raw[:200]}"}


def check_generation(index):
    print("\nGeneration quality checks (LLM-as-judge)")
    results = []
    for persona, question in GENERATION_CASES:
        result = chat_detailed(persona, question, index, backend=EVAL_BACKEND)
        scores = judge_answer(persona, question, result["answer"], result["sources"])
        results.append({"persona": persona, "question": question, "model": result["model"], **scores})
        note = f"  ({scores['note']})" if scores.get("note") else ""
        print(
            f"  {persona:20s} grounded={scores['grounded']} voice={scores['voice']} "
            f"answered={scores['answered']}{note}"
        )
        time.sleep(1)
    return results


def summarize(generation_results):
    def avg(key):
        return sum(r[key] for r in generation_results) / len(generation_results)

    return {"grounded": avg("grounded"), "voice": avg("voice"), "answered": avg("answered")}


def previous_report():
    paths = sorted(glob.glob(f"{RESULTS_DIR}/*.json"))
    if not paths:
        return None
    with open(paths[-1]) as f:
        return json.load(f)


def print_deltas(current_avgs, previous):
    if not previous:
        print("\n(no previous report to compare against)")
        return
    prev_avgs = summarize(previous["generation"])
    print("\nDelta vs previous run:")
    for key in ("grounded", "voice", "answered"):
        delta = current_avgs[key] - prev_avgs[key]
        sign = "+" if delta >= 0 else ""
        print(f"  {key}: {sign}{delta:.2f}")


def main():
    index = PersonaIndex()
    previous = previous_report()  # grab before this run's report overwrites the "latest"

    retrieval_results = check_retrieval(index)
    generation_results = check_generation(index)

    avgs = summarize(generation_results)
    retrieval_pass_rate = sum(r["pass"] for r in retrieval_results) / len(retrieval_results)
    print(f"\nRetrieval pass rate: {retrieval_pass_rate:.0%}")
    print(f"Generation averages -- grounded: {avgs['grounded']:.1f}/5  voice: {avgs['voice']:.1f}/5  answered: {avgs['answered']:.1f}/5")
    print_deltas(avgs, previous)

    os.makedirs(RESULTS_DIR, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat().replace(":", "-")
    report = {"timestamp": timestamp, "retrieval": retrieval_results, "generation": generation_results}
    path = f"{RESULTS_DIR}/{timestamp}.json"
    with open(path, "w") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved report to {path}")


if __name__ == "__main__":
    main()
