"""Local embedding service for ISO 26262 RAG."""

from __future__ import annotations

import math
import os

from ollama import Client

from tools.pdf_parser import parse_standard
from tools.text_chunker import chunk_document


EMBEDDING_MODEL = "qwen3-embedding:0.6b"
EMBEDDING_DIMENSION = 1024
BATCH_SIZE = 4

OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://ollama:11434",
)

QUERY_INSTRUCTION = (
    "Retrieve relevant functional safety passages "
    "that answer the query."
)


def embed_texts(
    texts: list[str],
    keep_alive: int | str = "1m",
) -> list[list[float]]:

    if not texts or len(texts) > BATCH_SIZE:
        raise ValueError("Embedding batch must contain 1-4 texts")

    if any(
        not isinstance(text, str) or not text.strip()
        for text in texts
    ):
        raise ValueError("Embedding input must be non-empty text")

    client = Client(
        host=OLLAMA_BASE_URL,
        timeout=180.0,
    )

    response = client.embed(
        model=EMBEDDING_MODEL,
        input=texts,
        truncate=False,
        keep_alive=keep_alive,
        options={"num_ctx": 2048},
    )

    vectors = response.embeddings

    if len(vectors) != len(texts):
        raise ValueError("Embedding count mismatch")

    for vector in vectors:
        if len(vector) != EMBEDDING_DIMENSION:
            raise ValueError("Invalid embedding dimension")

        if not all(math.isfinite(value) for value in vector):
            raise ValueError("Non-finite embedding values")

        if not any(value != 0 for value in vector):
            raise ValueError("Zero embedding vector")

    return vectors


def embed_query(query: str) -> list[float]:

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Query must be non-empty text")

    text = (
        f"Instruct: {QUERY_INSTRUCTION}\n"
        f"Query: {query.strip()}"
    )

    return embed_texts(
        [text],
        keep_alive=0,
    )[0]


def main() -> None:

    samples = []

    for part in (3, 4):
        document = parse_standard(part)
        chunks = chunk_document(document)

        if len(chunks) < 2:
            raise ValueError("Insufficient chunks for testing")

        samples.extend(chunks[:2])

    vectors = embed_texts(
        [chunk.text for chunk in samples],
        keep_alive=0,
    )

    print("Embedding model:", EMBEDDING_MODEL)
    print("Input chunks:", len(samples))
    print("Output vectors:", len(vectors))

    for chunk, vector in zip(samples, vectors):
        print(
            chunk.chunk_id,
            "Dimension:", len(vector),
        )

    print("Status: success")


if __name__ == "__main__":
    main()