"""Persona-filtered, tier-boosted semantic search over the local embedding index.

Run directly (`uv run retrieve.py`) for a self-check + live retrieval demo.
"""
import json

import numpy as np
from sentence_transformers import SentenceTransformer

from build_index import INDEX_META, INDEX_NPZ, MODEL_NAME

# ponytail: flat multipliers per tier, tune only if retrieval quality demands it.
# private = leaked/unfiltered, public-unscripted = live interviews/podcasts,
# public-formal = written and reviewed (letters, testimony) -- the baseline.
TIER_BOOST = {"private": 1.3, "public-unscripted": 1.15, "public-formal": 1.0}


class PersonaIndex:
    def __init__(self):
        self.model = SentenceTransformer(MODEL_NAME)
        self.embeddings = np.load(INDEX_NPZ)["embeddings"]
        self.meta = [json.loads(line) for line in open(INDEX_META)]

    def search(self, persona, query, k=5, tier_boost=TIER_BOOST):
        idx = [i for i, m in enumerate(self.meta) if persona in m["persons"]]
        if not idx:
            return []
        q_emb = self.model.encode(query, normalize_embeddings=True)
        sims = self.embeddings[idx] @ q_emb
        boost = np.array([tier_boost.get(self.meta[i]["tier"], 1.0) for i in idx])
        ranked = np.argsort(-(sims * boost))[:k]
        return [{**self.meta[idx[j]], "score": float(sims[j])} for j in ranked]


def _selfcheck():
    # tier boost must be able to promote a lower-similarity private chunk above a
    # higher-similarity public one -- verify the reordering math directly, no model needed.
    sims = np.array([0.50, 0.45])  # [public-formal, private]
    boost = np.array([TIER_BOOST["public-formal"], TIER_BOOST["private"]])
    ranked = np.argsort(-(sims * boost))
    assert list(ranked) == [1, 0], "private chunk should outrank public after boosting"


def demo():
    index = PersonaIndex()
    for persona, query in [
        ("Mark Zuckerberg", "What do you think about Elon Musk?"),
        ("Warren Buffett", "How do you think about risk when investing?"),
    ]:
        print(f"\n=== {persona}: {query!r} ===")
        results = index.search(persona, query, k=3)
        assert results, f"no results retrieved for {persona}"
        assert all(persona in r["persons"] for r in results), "persona filter leaked"
        for r in results:
            print(f"  [{r['tier']:>13}] {r['title']} ({r['date']}) score={r['score']:.3f}")
            print(f"    {r['text'][:150]}...")


if __name__ == "__main__":
    _selfcheck()
    demo()
