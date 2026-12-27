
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

TEST_CASES = [
    {
        "id": "RAG-TC01",
        "query": (
            "危害分析與風險評估應如何考量"
            "嚴重度、暴露率及可控性？"
        ),
        "expected_part": 3,
        "keywords": [
            "hazard analysis",
            "risk assessment",
            "severity",
            "exposure",
            "controllability"
        ]
    },
    {
        "id": "RAG-TC02",
        "query": (
            "系統層級的技術安全需求應如何分配"
            "至系統元件，並建立技術安全概念？"
        ),
        "expected_part": 4,
        "keywords": [
            "technical safety requirement",
            "technical safety concept",
            "system element",
            "system architectural design",
            "allocation"
        ]
    }
]


def main():
    manifest_path = INDEX_DIR / "manifest.json"

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    if manifest.get("status") != "success":
        raise RuntimeError("Knowledge index is incomplete")

    store = KnowledgeStore(INDEX_DIR)

    if store.count() != manifest["stored_chunks"]:
        raise RuntimeError("Knowledge index count mismatch")

    print("Knowledge chunks:", store.count())
    print("Top-K:", TOP_K)
    print("Part filter: None")

    passed = 0

    for case in TEST_CASES:
        print("=" * 60)
        print("Test:", case["id"])
        print("Query:", case["query"])
        print("Expected Part:", case["expected_part"])

        start = time.perf_counter()

        query_vector = embed_query(case["query"])

        result = store.query(
            query_vector,
            top_k=TOP_K
        )

        elapsed = time.perf_counter() - start

        relevant_hit = False

        for rank, (chunk_id, document, metadata, distance) in enumerate(
            zip(
                result["ids"][0],
                result["documents"][0],
                result["metadatas"][0],
                result["distances"][0]
            ),
            start=1
        ):
            normalized = " ".join(
                document.lower().split()
            )

            matched = [
                keyword
                for keyword in case["keywords"]
                if keyword in normalized
            ]

            if (
                metadata["part"] == case["expected_part"]
                and len(matched) >= 2
            ):
                relevant_hit = True

            print(f"Rank: {rank}")
            print("Source:", metadata["source"])
            print("Part:", metadata["part"])
            print("PDF Page:", metadata["pdf_page"])
            print("Chunk ID:", chunk_id)
            print("Cosine Distance:", round(distance, 4))
            print("Matched Keywords:", matched)
            print("-" * 40)

        print("Elapsed seconds:", round(elapsed, 3))

        if relevant_hit:
            passed += 1
            print("Screening Result: PASS")
        else:
            print("Screening Result: REVIEW_REQUIRED")

    print("=" * 60)
    print("Passed:", passed)
    print("Total:", len(TEST_CASES))
    print("Manual relevance review: PENDING")

    if passed == len(TEST_CASES):
        print("Screening Status: success")
    else:
        print("Screening Status: review_required")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
