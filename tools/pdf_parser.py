"""Parse ISO 26262:2018 PDF documents for local RAG indexing."""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


KNOWLEDGE_DIR = Path(
    os.getenv("ISO_KNOWLEDGE_DIR", "/knowledge")
)


@dataclass(frozen=True)
class PageText:
    source: str
    part: int
    edition: int
    pdf_page: int
    text: str


@dataclass
class ParsedDocument:
    source: str
    part: int
    total_pages: int
    pages: list[PageText]
    empty_pages: list[int]


def parse_standard(
    part: int,
    knowledge_dir: Path = KNOWLEDGE_DIR,
) -> ParsedDocument:

    if type(part) is not int or part not in range(1, 8):
        raise ValueError("Only ISO 26262 Parts 1-7 are supported")

    root = Path(knowledge_dir).resolve()
    filename = f"ISO-26262-{part}-2018.pdf"
    path = (root / filename).resolve()

    if path.parent != root:
        raise ValueError("Invalid knowledge document path")

    if not path.is_file():
        raise FileNotFoundError(filename)

    records = []
    empty_pages = []

    with path.open("rb") as stream:
        reader = PdfReader(stream)

        if reader.is_encrypted:
            raise ValueError("Encrypted PDF is not supported")

        total_pages = len(reader.pages)

        for page_number, page in enumerate(
            reader.pages, start=1
        ):
            text = (page.extract_text() or "").strip()

            if not text:
                empty_pages.append(page_number)
                continue

            records.append(
                PageText(
                    source=filename,
                    part=part,
                    edition=2018,
                    pdf_page=page_number,
                    text=text,
                )
            )

    if not records:
        raise ValueError("No extractable text was found")

    return ParsedDocument(
        source=filename,
        part=part,
        total_pages=total_pages,
        pages=records,
        empty_pages=empty_pages,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect ISO 26262 PDF extraction"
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
        try:
            result = parse_standard(part)

            print("Source:", result.source)
            print("Total pages:", result.total_pages)
            print("Text pages:", len(result.pages))
            print("Empty pages:", result.empty_pages)
            print("Status: success")
            print("-" * 40)

        except Exception as exc:
            print(f"Status: error ({type(exc).__name__})")
            print(str(exc))
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()