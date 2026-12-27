"""Build page-aware text chunks for local RAG indexing."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass

from tools.pdf_parser import ParsedDocument, parse_standard


CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200


@dataclass(frozen=True)
class TextChunk:
    chunk_id: str
    source: str
    part: int
    edition: int
    pdf_page: int
    chunk_index: int
    text: str


def split_text(
    text: str,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[str]:

    if chunk_size <= 0 or not 0 <= overlap < chunk_size:
        raise ValueError("Invalid chunk size or overlap")

    text = re.sub(r"\s+", " ", text).strip()

    if not text:
        return []

    chunks = []
    start = 0

    while start < len(text):
        end = min(start + chunk_size, len(text))

        # Prefer a word boundary before the size limit.
        if end < len(text):
            boundary = text.rfind(
                " ", start + chunk_size // 2, end
            )
            if boundary > start:
                end = boundary

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        if end == len(text):
            break

        # Overlap while guaranteeing forward progress.
        next_start = max(start + 1, end - overlap)

        boundary = text.find(" ", next_start, end)
        if boundary != -1:
            next_start = boundary + 1

        start = next_start

    return chunks


def chunk_document(
    document: ParsedDocument,
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[TextChunk]:

    results = []

    for page in document.pages:
        texts = split_text(page.text, chunk_size, overlap)

        for index, text in enumerate(texts, start=1):
            chunk_id = (
                f"ISO26262-{page.edition}"
                f"-P{page.part:02d}"
                f"-PDF{page.pdf_page:04d}"
                f"-C{index:03d}"
            )

            results.append(
                TextChunk(
                    chunk_id=chunk_id,
                    source=page.source,
                    part=page.part,
                    edition=page.edition,
                    pdf_page=page.pdf_page,
                    chunk_index=index,
                    text=text,
                )
            )

    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect page-aware text chunks"
    )

    parser.add_argument(
        "--parts",
        type=int,
        nargs="+",
        choices=range(1, 8),
        default=[3, 4],
    )

    args = parser.parse_args()

    for part in args.parts:
        document = parse_standard(part)
        chunks = chunk_document(document)

        expected_pages = {
            page.pdf_page for page in document.pages
        }

        covered_pages = {
            chunk.pdf_page for chunk in chunks
        }

        unique_ids = {
            chunk.chunk_id for chunk in chunks
        }

        valid = (
            bool(chunks)
            and expected_pages == covered_pages
            and len(unique_ids) == len(chunks)
            and all(
                0 < len(chunk.text) <= CHUNK_SIZE
                for chunk in chunks
            )
        )

        print("Source:", document.source)
        print("Text pages:", len(document.pages))
        print("Chunks:", len(chunks))
        print("Covered pages:", len(covered_pages))
        print("Unique chunk IDs:", len(unique_ids))

        print(
            "Max chunk length:",
            max((len(c.text) for c in chunks), default=0),
        )

        print("Status:", "success" if valid else "error")
        print("-" * 40)

        if not valid:
            raise SystemExit(1)


if __name__ == "__main__":
    main()