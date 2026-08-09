"""Build a local, tiered embedding index over the persona corpus.

ponytail: brute-force cosine search over a numpy array, not FAISS/Chroma/pgvector --
at this corpus size (a few thousand chunks) exact search is milliseconds, so an ANN
index would only add complexity with no speed benefit. Revisit if the corpus grows
past ~50k chunks.
"""
import json

import numpy as np
from sentence_transformers import SentenceTransformer

SOURCES = ["techemails.jsonl", "persona_augment.jsonl", "transcripts.jsonl"]
MODEL_NAME = "all-MiniLM-L6-v2"
CHUNK_WORDS = 350
CHUNK_OVERLAP = 50

INDEX_NPZ = "index.npz"
INDEX_META = "index_meta.jsonl"


def chunk_text(text, size=CHUNK_WORDS, overlap=CHUNK_OVERLAP):
    words = text.split()
    if len(words) <= size:
        return [text]
    chunks = []
    start = 0
    while start < len(words):
        chunks.append(" ".join(words[start : start + size]))
        start += size - overlap
    return chunks


def load_rows():
    rows = []
    for path in SOURCES:
        rows.extend(json.loads(line) for line in open(path))
    return rows


def build():
    model = SentenceTransformer(MODEL_NAME)
    rows = load_rows()

    chunks, meta = [], []
    for row in rows:
        for i, chunk in enumerate(chunk_text(row["body_text"])):
            if not chunk.strip():
                continue
            chunks.append(chunk)
            meta.append(
                {
                    "persons": row["tags"],
                    "tier": row["tier"],
                    "company": row["company"],
                    "title": row["title"],
                    "date": row["date"],
                    "slug": row["slug"],
                    "chunk_index": i,
                    "text": chunk,
                }
            )

    print(f"Embedding {len(chunks)} chunks from {len(rows)} documents...")
    embeddings = model.encode(
        chunks, batch_size=64, show_progress_bar=True, normalize_embeddings=True
    )

    np.savez(INDEX_NPZ, embeddings=embeddings.astype(np.float32))
    with open(INDEX_META, "w") as f:
        for m in meta:
            f.write(json.dumps(m) + "\n")
    print(f"Wrote {len(chunks)} vectors -> {INDEX_NPZ} + {INDEX_META}")


def _selfcheck():
    short = "one two three"
    assert chunk_text(short, size=10) == [short]
    long_text = " ".join(f"w{i}" for i in range(100))
    parts = chunk_text(long_text, size=40, overlap=10)
    assert len(parts) == 4, parts
    assert parts[0].split()[0] == "w0"
    assert parts[-1].split()[-1] == "w99"


if __name__ == "__main__":
    _selfcheck()
    build()
