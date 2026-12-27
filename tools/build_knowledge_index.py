
import os
import json
import time
import hashlib
from pathlib import Path

from .pdf_parser import parse_standard
from .text_chunker import chunk_document
from .embedding import (
    embed_texts,
    EMBEDDING_MODEL,
    EMBEDDING_DIMENSION,
    BATCH_SIZE
)
from .knowledge_store import (
    KnowledgeStore,
    COLLECTION_NAME
)


PARTS = (3, 4)

KNOWLEDGE_DIR = Path(
    os.getenv("ISO_KNOWLEDGE_DIR", "/knowledge")
)

INDEX_DIR = Path(
    os.getenv("ISO_INDEX_DIR", "/index")
)


def main():
    start = time.perf_counter()

    INDEX_DIR.mkdir(parents=True, exist_ok=True)

    if any(INDEX_DIR.iterdir()):
        raise RuntimeError(
            "Index directory is not empty. "
            "Use a new directory to avoid overwriting data."
        )

    all_chunks = []
    sources = []

    for part in PARTS:
        source_path = (
            KNOWLEDGE_DIR / f"ISO-26262-{part}-2018.pdf"
        )

        document = parse_standard(
            part,
            knowledge_dir=KNOWLEDGE_DIR
        )

        chunks = chunk_document(
            document,
            chunk_size=1200,
            overlap=200
        )

        if not chunks:
            raise RuntimeError(
                f"No chunks found for Part {part}"
            )

        all_chunks.extend(chunks)

        sources.append({
            "source": source_path.name,
            "part": part,
            "sha256": hashlib.sha256(
                source_path.read_bytes()
            ).hexdigest(),
            "total_pages": document.total_pages,
            "text_pages": len(document.pages),
            "chunk_count": len(chunks)
        })

        print(
            f"Part {part}: {len(chunks)} chunks",
            flush=True
        )

    expected_ids = {c.chunk_id for c in all_chunks}

    if len(expected_ids) != len(all_chunks):
        raise RuntimeError("Duplicate chunk IDs")

    total = len(all_chunks)
    store = KnowledgeStore(INDEX_DIR)

    print("Total chunks:", total, flush=True)
    print("Embedding model:", EMBEDDING_MODEL, flush=True)

    for offset in range(0, total, BATCH_SIZE):
        batch = all_chunks[offset:offset + BATCH_SIZE]

        completed = offset + len(batch)

        vectors = embed_texts(
            [chunk.text for chunk in batch],
            keep_alive=0 if completed == total else "1m"
        )

        store.upsert_chunks(batch, vectors)

        print(
            f"Indexed: {completed}/{total}",
            flush=True
        )

    actual_count = store.count()

    if actual_count != total:
        raise RuntimeError("Index count mismatch")

    records = store.collection.get(
        include=["metadatas"]
    )

    if set(records["ids"]) != expected_ids:
        raise RuntimeError("Stored chunk ID mismatch")

    for metadata in records["metadatas"]:
        if not metadata or not all(
            key in metadata
            for key in (
                "source",
                "part",
                "edition",
                "pdf_page",
                "chunk_index"
            )
        ):
            raise RuntimeError("Missing source metadata")

    elapsed = round(time.perf_counter() - start, 2)

    manifest = {
        "status": "success",
        "collection": COLLECTION_NAME,
        "embedding_model": EMBEDDING_MODEL,
        "embedding_dimension": EMBEDDING_DIMENSION,
        "chunk_size": 1200,
        "chunk_overlap": 200,
        "parts": list(PARTS),
        "sources": sources,
        "total_chunks": total,
        "stored_chunks": actual_count,
        "build_seconds": elapsed
    }

    manifest_path = INDEX_DIR / "manifest.json"

    temp_path = INDEX_DIR / "manifest.tmp"

    temp_path.write_text(
        json.dumps(
            manifest,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    temp_path.replace(manifest_path)

    print("----------------------------------------")
    print("Expected chunks:", total)
    print("Indexed chunks:", actual_count)
    print("Chunk ID verification: PASS")
    print("Source metadata verification: PASS")
    print("Manifest:", manifest_path)
    print("Build seconds:", elapsed)
    print("Status: success")


if __name__ == "__main__":
    main()
