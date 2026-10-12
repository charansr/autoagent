"""
Chunks raw Reddit posts from data/raw_reddit.jsonl into ~300-token segments
for downstream embedding and RAG ingestion.

Run:
    source .venv/bin/activate
    python scripts/chunk_reddit.py

Input:  data/raw_reddit.jsonl  (output of scrape_reddit.py)
Output: data/chunks_reddit.jsonl — one JSON chunk per line.

Each chunk carries the full metadata needed to populate the embeddings table:
  content, source, make, model, year_min, year_max, post_id,
  chunk_index, total_chunks, url

Why 300 tokens with 30-token overlap?
  - 300 tokens ≈ 1 paragraph — semantically tight enough for a meaningful embedding
  - Overlap preserves context at boundaries so a sentence split across chunks
    doesn't lose its meaning in either chunk
  - cl100k_base is the tokenizer used by text-embedding-3-small, so token
    counts here exactly match what OpenAI will see
"""
import json
from pathlib import Path

import tiktoken

IN_PATH  = Path("data/raw_reddit.jsonl")
OUT_PATH = Path("data/chunks_reddit.jsonl")

CHUNK_SIZE    = 300   # target tokens per chunk
CHUNK_OVERLAP = 30    # overlap between adjacent chunks


def chunk_tokens(tokens: list[int], size: int, overlap: int) -> list[list[int]]:
    chunks = []
    start = 0
    while start < len(tokens):
        end = start + size
        chunks.append(tokens[start:end])
        if end >= len(tokens):
            break
        start = end - overlap
    return chunks


def chunk_posts() -> None:
    enc = tiktoken.get_encoding("cl100k_base")

    if not IN_PATH.exists():
        print(f"Input file not found: {IN_PATH}")
        print("Run scripts/scrape_reddit.py first.")
        return

    total_chunks = 0
    total_posts  = 0

    with IN_PATH.open() as fin, OUT_PATH.open("w") as fout:
        for line in fin:
            post = json.loads(line)
            total_posts += 1

            title = post.get("title", "")
            body  = post.get("body", "")
            text  = f"{title}\n\n{body}".strip()

            tokens = enc.encode(text)
            chunks = chunk_tokens(tokens, CHUNK_SIZE, CHUNK_OVERLAP)

            year = post.get("year")

            for i, chunk_tok in enumerate(chunks):
                content = enc.decode(chunk_tok)
                record = {
                    "content":      content,
                    "source":       "reddit",
                    "make":         post.get("make"),
                    "model":        None,          # Reddit posts rarely state model explicitly
                    "year_min":     year,
                    "year_max":     year,
                    "post_id":      post["post_id"],
                    "chunk_index":  i,
                    "total_chunks": len(chunks),
                    "url":          post.get("url"),
                }
                fout.write(json.dumps(record) + "\n")
                total_chunks += 1

    print(f"Done. {total_posts} posts → {total_chunks} chunks → {OUT_PATH}")


if __name__ == "__main__":
    chunk_posts()
