
import os
import json
import time
from pathlib import Path

from .embedding import embed_query
from .knowledge_store import KnowledgeStore


INDEX_DIR = Path(
    os.getenv("ISO_INDEX_DIR", "/index")
)

TOP_K = 5

ORIGINAL_QUERY = (
    "系統層級的技術安全需求應如何分配"
    "至系統元件，並建立技術安全概念？"
)

SUB_QUERIES = [
    "如何建立系統架構設計與技術安全概念，"
    "並確認系統架構滿足技術安全需求？",

    "技術安全需求如何分配至系統架構設計元件，"
    "並決定由系統、硬體或軟體實作？"
]

TARGET_PAGES = {
    (4, 17),
    (4, 19)
}


def retrieve(store, query):
    vector = embed_query(query)

    result = store.query(
        vector,
        top_k=TOP_K
    )

    records = []

    for chunk_id, metadata, distance in zip(
        result["ids"][0],
        result["metadatas"][0],
        result["distances"][0]
    ):
        records.append({
            "chunk_id": chunk_id,
            "part": metadata["part"],
            "pdf_page": metadata["pdf_page"],
            "source": metadata["source"],
            "distance": distance
        })

    return records


def merge_results(result_lists):
    merged = []
    seen = set()

    for rank in range(TOP_K):
        for records in result_lists:

            if rank >= len(records):
                continue

            record = records[rank]

            if record["chunk_id"] in seen:
                continue

            merged.append(record)
            seen.add(record["chunk_id"])

            if len(merged) >= TOP_K:
                return merged

    return merged


def evaluate(name, records, elapsed):
    print("=" * 60)
    print("Method:", name)

    hits = set()

    for rank, record in enumerate(records, start=1):
        page = (
            record["part"],
            record["pdf_page"]
        )

        if page in TARGET_PAGES:
            hits.add(page)

        print(
            f"Rank {rank}: "
            f"Part {record['part']}, "
            f"PDF Page {record['pdf_page']}, "
            f"Distance {record['distance']:.4f}"
        )

        print("Chunk ID:", record["chunk_id"])

    print("Returned chunks:", len(records))
    print("Target pages found:", sorted(hits))
    print("Target coverage:", len(hits), "/", len(TARGET_PAGES))
    print("Elapsed seconds:", round(elapsed, 3))

    return hits


def main():
    manifest = json.loads(
        (INDEX_DIR / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    store = KnowledgeStore(INDEX_DIR)

    if (
        manifest.get("status") != "success"
        or store.count() != manifest["stored_chunks"]
    ):
        raise RuntimeError("Invalid knowledge index")

    print("Knowledge chunks:", store.count())

    start = time.perf_counter()

    baseline = retrieve(
        store,
        ORIGINAL_QUERY
    )

    baseline_seconds = time.perf_counter() - start

    baseline_hits = evaluate(
        "A - Original Query",
        baseline,
        baseline_seconds
    )

    start = time.perf_counter()

    all_results = []

    for index, query in enumerate(SUB_QUERIES, start=1):
        print("Sub-query", index, ":", query)

        all_results.append(
            retrieve(store, query)
        )

    improved = merge_results(all_results)

    improved_seconds = time.perf_counter() - start

    improved_hits = evaluate(
        "B - Query Decomposition",
        improved,
        improved_seconds
    )

    candidate_pages = {
        (record["part"], record["pdf_page"])
        for records in all_results
        for record in records
    }

    candidate_hits = candidate_pages & TARGET_PAGES

    print("=" * 60)
    print("Baseline coverage:", len(baseline_hits), "/ 2")
    print("Decomposition coverage:", len(improved_hits), "/ 2")
    print("Candidate coverage:", len(candidate_hits), "/ 2")

    if (
        improved_hits == TARGET_PAGES
        and len(improved_hits) > len(baseline_hits)
    ):
        print("Improvement Result: PASS")
    else:
        print("Improvement Result: REVIEW_REQUIRED")

    print("Experiment Status: success")


if __name__ == "__main__":
    main()
