"""Chunk help docs, embed them with Ollama, store them in Qdrant.

Run from the repo root:
    uv run python agent/ingest.py                          # index data/docs
    uv run python agent/ingest.py --source s3 --bucket B   # index docs/ in S3
    uv run python agent/ingest.py --query "..."            # test a search
"""
import argparse
import os
import uuid
from pathlib import Path

import boto3
import ollama
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

DOCS_DIR = Path("data/docs")
COLLECTION = "help_docs"
EMBED_MODEL = "nomic-embed-text"  # 768-dimension vectors
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")  # set by Docker
CHUNK_WORDS = 300   # roughly 400 tokens
OVERLAP_WORDS = 50


def chunk_words(text: str, size: int = CHUNK_WORDS, overlap: int = OVERLAP_WORDS) -> list[str]:
    words = text.split()
    if not words:
        return []
    chunks, start = [], 0
    while start < len(words):
        chunks.append(" ".join(words[start:start + size]))
        if start + size >= len(words):
            break
        start += size - overlap
    return chunks


def embed(texts: list[str], prefix: str) -> list[list[float]]:
    # nomic-embed-text expects a task prefix on every input
    resp = ollama.embed(model=EMBED_MODEL, input=[prefix + t for t in texts])
    return resp["embeddings"]


def load_local() -> list[tuple[str, str]]:
    files = sorted(p for p in DOCS_DIR.glob("*") if p.suffix in {".md", ".txt"})
    return [(p.name, p.read_text(encoding="utf-8")) for p in files]


def load_s3(bucket: str, prefix: str = "docs/") -> list[tuple[str, str]]:
    s3 = boto3.client("s3")
    docs = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if key.endswith((".md", ".txt")):
                body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
                docs.append((key.rsplit("/", 1)[-1], body))  # same name as local -> same ids
    return sorted(docs)


def ingest(client: QdrantClient, docs: list[tuple[str, str]]) -> None:
    if not client.collection_exists(COLLECTION):
        client.create_collection(
            COLLECTION, vectors_config=VectorParams(size=768, distance=Distance.COSINE)
        )
    total = 0
    for name, text in docs:
        title = text.strip().splitlines()[0].lstrip("# ").strip() if text.strip() else name
        chunks = chunk_words(text)
        if not chunks:
            continue
        vectors = embed(chunks, "search_document: ")
        points = [
            PointStruct(
                # same file + position -> same id, so re-running updates instead of duplicating
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{name}:{i}")),
                vector=vec,
                payload={"source": name, "title": title, "chunk": i, "text": chunk},
            )
            for i, (chunk, vec) in enumerate(zip(chunks, vectors))
        ]
        client.upsert(COLLECTION, points=points)
        total += len(points)
        print(f"{name}: {len(points)} chunks")
    print(f"Done: {total} chunks from {len(docs)} files in '{COLLECTION}'")


def search(client: QdrantClient, query: str, k: int = 3) -> None:
    vec = embed([query], "search_query: ")[0]
    hits = client.query_points(COLLECTION, query=vec, limit=k).points
    for h in hits:
        print(f"{h.score:.3f}  {h.payload['source']}#{h.payload['chunk']}  {h.payload['text'][:100]}...")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", help="test a search instead of indexing")
    ap.add_argument("--source", choices=["local", "s3"], default="local")
    ap.add_argument("--bucket", help="S3 bucket name (with --source s3)")
    args = ap.parse_args()
    qc = QdrantClient(url=QDRANT_URL)
    if args.query:
        search(qc, args.query)
    elif args.source == "s3":
        if not args.bucket:
            ap.error("--bucket is required with --source s3")
        ingest(qc, load_s3(args.bucket))
    else:
        ingest(qc, load_local())