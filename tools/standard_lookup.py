
import os
import json
from pathlib import Path

from .embedding import (
    embed_query,
    EMBEDDING_MODEL,
    EMBEDDING_DIMENSION
)
from .knowledge_store import (
    KnowledgeStore,
    COLLECTION_NAME
)


INDEX_DIR = Path(
    os.getenv("ISO_INDEX_DIR", "/index")
)

TOP_K = 5


def retrieve(store, query, part=None):
    vector = embed_query(query)

    result = store.query(
        vector,
        top_k=TOP_K,
        part=part
    )

    sources = []

    for chunk_id, document, metadata, distance in zip(
        result["ids"][0],
        result["documents"][0],
        result["metadatas"][0],
        result["distances"][0]
    ):
        sources.append({
            "chunk_id": chunk_id,
            "source": metadata["source"],
            "part": metadata["part"],
            "edition": metadata["edition"],
            "pdf_page": metadata["pdf_page"],
            "chunk_index": metadata["chunk_index"],
            "distance": float(distance),
            "retrieval_query": query,
            "text": document
        })

    return sources


def merge_sources(result_lists):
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


def standard_lookup(query, part=None, sub_queries=None):
    try:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must not be empty")

        if sub_queries is not None:
            if (
                not isinstance(sub_queries, list)
                or len(sub_queries) != 2
                or not all(
                    isinstance(q, str) and q.strip()
                    for q in sub_queries
                )
            ):
                raise ValueError(
                    "Exactly two non-empty sub-queries required"
                )

            if len(set(q.strip() for q in sub_queries)) != 2:
                raise ValueError("Duplicate sub-queries")

        manifest = json.loads(
            (INDEX_DIR / "manifest.json").read_text(
                encoding="utf-8"
            )
        )

        if (
            manifest.get("status") != "success"
            or manifest.get("collection") != COLLECTION_NAME
            or manifest.get("embedding_model") != EMBEDDING_MODEL
            or manifest.get("embedding_dimension")
            != EMBEDDING_DIMENSION
        ):
            raise ValueError("Invalid knowledge index manifest")

        if part is not None:
            if (
                type(part) is not int
                or part not in manifest["parts"]
            ):
                raise ValueError(
                    "Requested ISO part is not indexed"
                )

        store = KnowledgeStore(INDEX_DIR)

        if store.count() != manifest["stored_chunks"]:
            raise ValueError("Knowledge index count mismatch")

        if sub_queries:
            queries = sub_queries
            mode = "query_decomposition"
        else:
            queries = [query]
            mode = "single_query"

        result_lists = [
            retrieve(store, q, part)
            for q in queries
        ]

        sources = merge_sources(result_lists)

        if not sources:
            raise ValueError("No retrieved sources")

        return {
            "status": "success",
            "summary": {
                "query": query,
                "mode": mode,
                "query_count": len(queries),
                "result_count": len(sources),
                "part_filter": part
            },
            "sources": sources,
            "message": (
                "Retrieved candidate passages. "
                "Relevance and ISO compliance are not established."
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "summary": {},
            "sources": [],
            "message": f"{type(exc).__name__}: {exc}"
        }


def main():
    query = (
        "系統層級的技術安全需求應如何分配"
        "至系統元件，並建立技術安全概念？"
    )

    result = standard_lookup(
        query=query,
        sub_queries=[
            "如何建立系統架構設計與技術安全概念，"
            "並確認系統架構滿足技術安全需求？",

            "技術安全需求如何分配至系統架構設計元件，"
            "並決定由系統、硬體或軟體實作？"
        ]
    )

    print("Status:", result["status"])
    print("Message:", result["message"])
    print("Summary:", result["summary"])

    assert result["status"] == "success"
    assert result["summary"]["result_count"] == 5

    ids = set()
    pages = set()

    for rank, source in enumerate(
        result["sources"], start=1
    ):
        ids.add(source["chunk_id"])
        pages.add((source["part"], source["pdf_page"]))

        assert source["text"]

        print(
            f"Rank {rank}: "
            f"Part {source['part']}, "
            f"PDF Page {source['pdf_page']}"
        )

        print("Chunk ID:", source["chunk_id"])

    assert len(ids) == 5
    assert {(4, 17), (4, 19)}.issubset(pages)

    invalid = standard_lookup("")

    assert invalid["status"] == "error"

    print("Duplicate removal: PASS")
    print("Target page coverage: PASS")
    print("Invalid input handling: PASS")
    print("Tool test status: success")


if __name__ == "__main__":
    main()
