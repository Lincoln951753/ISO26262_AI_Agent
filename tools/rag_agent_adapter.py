"""Bridge the ISO knowledge lookup to the existing Agent observation contract."""

from __future__ import annotations

import json
import math
from typing import Any

from langchain_core.tools import tool


@tool("standard_lookup")
def lookup_standard(
    query: str,
    part: int | None = None,
    sub_queries: list[str] | None = None,
) -> str:
    """Retrieve candidate ISO 26262 standard passages, not Excel findings or compliance decisions.

    Args:
        query: Copy the original review goal exactly.
        part: ISO part number, only when explicitly requested; otherwise omit.
        sub_queries: Optional two focused questions derived from a compound goal.
    """
    # Keep the existing Excel-only path independent of ChromaDB imports.
    from tools.standard_lookup import standard_lookup

    return json.dumps(
        standard_lookup(query=query, part=part, sub_queries=sub_queries),
        ensure_ascii=False,
    )


def valid_lookup_success(value: dict[str, Any]) -> bool:
    """Validate source metadata and the retrieval observation, not relevance."""
    summary, sources = value.get("summary"), value.get("sources")
    if not isinstance(summary, dict) or not isinstance(sources, list):
        return False
    mode = summary.get("mode")
    query = summary.get("query")
    count = summary.get("result_count")
    part_filter = summary.get("part_filter")
    if (
        not isinstance(query, str) or not query.strip()
        or type(count) is not int or not 1 <= count <= 5
        or count != len(sources)
        or mode not in ("single_query", "query_decomposition")
        or type(summary.get("query_count")) is not int
        or summary["query_count"] != (1 if mode == "single_query" else 2)
        or (part_filter is not None and
            (type(part_filter) is not int or not 1 <= part_filter <= 7))
    ):
        return False

    seen: set[str] = set()
    for source in sources:
        if not isinstance(source, dict):
            return False
        part = source.get("part")
        page = source.get("pdf_page")
        index = source.get("chunk_index")
        chunk_id = source.get("chunk_id")
        distance = source.get("distance")
        text = source.get("text")
        retrieval_query = source.get("retrieval_query")
        if (
            type(part) is not int or not 1 <= part <= 7
            or type(page) is not int or page < 1
            or type(index) is not int or index < 1
            or str(source.get("edition")) != "2018"
            or (part_filter is not None and part != part_filter)
            or source.get("source") != f"ISO-26262-{part}-2018.pdf"
            or not isinstance(chunk_id, str)
            or chunk_id != f"ISO26262-2018-P{part:02d}-PDF{page:04d}-C{index:03d}"
            or chunk_id in seen
            or type(distance) not in (int, float)
            or not math.isfinite(distance)
            or not -1e-6 <= distance <= 2.000001
            or not isinstance(text, str) or not text.strip()
            or not isinstance(retrieval_query, str) or not retrieval_query.strip()
            or (mode == "single_query" and retrieval_query != query)
        ):
            return False
        seen.add(chunk_id)
    return True


def render_lookup_sources(value: dict[str, Any]) -> str:
    """Deterministic candidate-source report; no generated standard interpretation."""
    summary = value["summary"]
    lines = [
        "ISO 26262 標準知識檢索已完成（工具執行成功）。",
        f"檢索方式：{summary['mode']}；候選來源：{summary['result_count']} 筆。",
    ]
    for rank, source in enumerate(value["sources"], start=1):
        lines.append(
            f"- {rank}. ISO 26262-{source['part']}:2018，"
            f"PDF 第 {source['pdf_page']} 頁，{source['chunk_id']}。"
        )
    lines.append("注意：以上僅為候選來源，尚未產生條文解釋或判定符合性。")
    return "\n".join(lines)


def lookup_observation_for_log(content: str) -> str:
    """Avoid printing licensed passages in shared CLI evidence."""
    try:
        value = json.loads(content)
        if not isinstance(value, dict):
            raise ValueError("Expected a JSON object")
        if isinstance(value.get("sources"), list):
            for source in value["sources"]:
                if isinstance(source, dict):
                    source.pop("text", None)
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return '{"status":"error","message":"Invalid RAG observation omitted"}'
