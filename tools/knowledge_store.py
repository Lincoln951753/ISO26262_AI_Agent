
import os
import math
import tempfile

import chromadb

from .text_chunker import TextChunk
from .embedding import EMBEDDING_MODEL, EMBEDDING_DIMENSION


COLLECTION_NAME = "iso26262_2018_qwen3_1024_v1"
INDEX_DIR = os.getenv("ISO_INDEX_DIR", "/index")


class KnowledgeStore:

    def __init__(self, index_dir=INDEX_DIR):
        self.client = chromadb.PersistentClient(
            path=str(index_dir)
        )

        self.collection = self.client.get_or_create_collection(
            name=COLLECTION_NAME,
            embedding_function=None,
            configuration={
                "hnsw": {"space": "cosine"}
            },
            metadata={
                "embedding_model": EMBEDDING_MODEL,
                "embedding_dimension": EMBEDDING_DIMENSION,
                "schema_version": 1
            }
        )

        metadata = self.collection.metadata or {}

        if (
            metadata.get("embedding_model") != EMBEDDING_MODEL
            or metadata.get("embedding_dimension")
            != EMBEDDING_DIMENSION
            or metadata.get("schema_version") != 1
        ):
            raise ValueError("Incompatible collection metadata")

    @staticmethod
    def validate_vector(vector):
        if len(vector) != EMBEDDING_DIMENSION:
            raise ValueError("Invalid embedding dimension")

        if not all(math.isfinite(v) for v in vector):
            raise ValueError("Invalid embedding values")

        if not any(vector):
            raise ValueError("Zero embedding vector")

    def upsert_chunks(self, chunks, vectors):
        if not chunks or len(chunks) != len(vectors):
            raise ValueError("Invalid chunk/vector count")

        ids = [c.chunk_id for c in chunks]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate chunk IDs")

        for vector in vectors:
            self.validate_vector(vector)

        self.collection.upsert(
            ids=ids,
            embeddings=vectors,
            documents=[c.text for c in chunks],
            metadatas=[
                {
                    "source": c.source,
                    "part": c.part,
                    "edition": c.edition,
                    "pdf_page": c.pdf_page,
                    "chunk_index": c.chunk_index
                }
                for c in chunks
            ]
        )

    def count(self):
        return self.collection.count()

    def query(self, vector, top_k=5, part=None):
        self.validate_vector(vector)

        if top_k < 1:
            raise ValueError("Invalid top_k")

        if part is not None and part not in range(1, 8):
            raise ValueError("Invalid ISO 26262 part")

        if self.count() == 0:
            raise ValueError("Knowledge store is empty")

        options = {
            "query_embeddings": [vector],
            "n_results": min(top_k, self.count()),
            "include": [
                "documents",
                "metadatas",
                "distances"
            ]
        }

        if part is not None:
            options["where"] = {"part": part}

        return self.collection.query(**options)


def main():
    with tempfile.TemporaryDirectory() as db_dir:
        store = KnowledgeStore(db_dir)

        chunks = [
            TextChunk(
                chunk_id="probe-001",
                source="probe-part3.pdf",
                part=3,
                edition=2018,
                pdf_page=1,
                chunk_index=1,
                text="Traceability sample"
            ),
            TextChunk(
                chunk_id="probe-002",
                source="probe-part4.pdf",
                part=4,
                edition=2018,
                pdf_page=2,
                chunk_index=1,
                text="Evidence sample"
            )
        ]

        v1 = [1.0, 0.0] + [0.0] * 1022
        v2 = [0.0, 1.0] + [0.0] * 1022

        store.upsert_chunks(chunks, [v1, v2])
        store.upsert_chunks(chunks, [v1, v2])

        result = store.query(v1, top_k=1)
        filtered = store.query(v1, top_k=1, part=4)

        assert store.count() == 2
        assert result["ids"][0][0] == "probe-001"
        assert filtered["ids"][0][0] == "probe-002"
        assert result["metadatas"][0][0]["pdf_page"] == 1
        assert math.isclose(
            result["distances"][0][0],
            0.0,
            abs_tol=1e-6
        )

        print("Collection:", COLLECTION_NAME)
        print("Embedding model:", EMBEDDING_MODEL)
        print("Collection count:", store.count())
        print("Duplicate upsert: PASS")
        print("Top-1 result:", result["ids"][0][0])
        print("Cosine distance:", result["distances"][0][0])
        print("Metadata filter:", filtered["ids"][0][0])
        print("Source metadata: PASS")
        print("Status: success")


if __name__ == "__main__":
    main()
