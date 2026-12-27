"""ISO 26262 document review Agent (Assignment 4: standard retrieval).

Architecture: LLM Tool Calling -> Python Tool -> Observation -> state-based
Decision -> deterministic Excel result or evidence-constrained RAG draft -> final result or error.
The tools provide review assistance, not an ISO 26262 compliance decision.
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, MessagesState, StateGraph

from tools.traceability_check import traceability_check as run_check
from tools.evidence_check import evidence_check as run_evidence
from tools.rag_agent_adapter import (
    lookup_standard,
    valid_lookup_success,
    render_lookup_sources,
    lookup_observation_for_log,
)


# The container mounts/copies its project into /app; resolve relative to this
# program to support ordinary local Python execution as well.
DATA_DIR = Path(__file__).resolve().parent / "test_data"
MODEL_NAME = os.getenv("OLLAMA_MODEL", "qwen3:4b-instruct")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
MAX_LLM_ATTEMPTS = 2  # One initial request + at most one bounded retry.


class ReviewState(MessagesState):
    """LangGraph state; `messages` uses the built-in append reducer."""

    requested_file: str
    review_goal: str
    review_sub_query_1: str
    review_sub_query_2: str
    llm_attempts: int
    llm_error: str
    tool_decision: dict[str, Any]
    verified_result: dict[str, Any]
    selected_tool: str
    bound_tool_arguments: dict[str, Any]
    rag_generation: dict[str, Any]
    rag_answer_text: str


def _run_excel(file_path: str, checker) -> str:
    if (
        not isinstance(file_path, str)
        or not file_path
        or file_path.strip() != file_path
        or file_path in (".", "..")
        or "/" in file_path
        or "\\" in file_path
        or "\x00" in file_path
        or not file_path.lower().endswith(".xlsx")
    ):
        result = {
            "status": "error",
            "message": "Only .xlsx filenames in test_data are allowed",
        }
    else:
        try:
            result = checker(str(DATA_DIR / file_path))
        except Exception as exc:
            result = {"status": "error", "message": f"Tool execution failed: {exc}"}
    return json.dumps(result, ensure_ascii=False)


@tool("traceability_check")
def check_excel(file_path: str) -> str:
    """Check SG/FSR/TSR hierarchy, requirement IDs, parent references and missing child links. Not verification evidence.

    Args:
        file_path: A single .xlsx filename in test_data.
    """
    return _run_excel(file_path, run_check)


@tool("evidence_check")
def check_evidence(file_path: str) -> str:
    """Check TSR verification evidence records: missing evidence, evidence-to-TSR references, test case IDs, missing or FAIL test results.

    Args:
        file_path: A single .xlsx filename in test_data.
    """
    return _run_excel(file_path, run_evidence)


TOOLS = {
    "traceability_check": check_excel,
    "evidence_check": check_evidence,
    "standard_lookup": lookup_standard,
}
SUMMARY_KEYS = {
    "traceability_check": ("SG_count", "FSR_count", "TSR_count", "issue_count"),
    "evidence_check": ("TSR_count", "Evidence_count", "issue_count"),
}

SYSTEM_PROMPT = """You are a functional safety document review assistant.
Choose exactly ONE tool according to the user's review goal, not the filename.
- traceability_check: SG/FSR/TSR hierarchy, duplicate requirement IDs, invalid parent links, missing child requirements.
- evidence_check: TSR verification evidence, evidence references to TSR, test case IDs, missing test results, FAIL test records.
- standard_lookup: questions about ISO 26262 principles, requirements, concepts or standard source passages, rather than checking Excel records.
If the task concerns checking spreadsheet verification evidence, select evidence_check even when TSR or references are mentioned.
Use exactly the supplied .xlsx filename for Excel tools. Do not invent filenames, IDs, rows, results or ISO clauses.
For standard_lookup copy the review goal into query; the program binds the actual query to the original REVIEW_GOAL. Omit part unless the user explicitly requests a particular ISO part.
For a compound standard question, you may provide exactly two distinct focused sub_queries derived from the goal; otherwise omit sub_queries.
Standard lookup retrieves candidate passages. Excel tools check project-defined spreadsheet records. Neither determines ISO 26262 compliance.
The program validates the tool observation and generates the final answer.
"""


# The LLM selects the Tool; it does NOT execute Python or read Excel itself.
model = ChatOllama(
    model=MODEL_NAME,
    base_url=OLLAMA_BASE_URL,
    temperature=0,
    keep_alive=0,  # Release the chat model before embedding retrieval.
)
model_with_tools = model.bind_tools(list(TOOLS.values()))


def agent_node(state: ReviewState) -> dict[str, Any]:
    """Ask the LLM to choose a tool; return errors as state, not exceptions."""
    attempts = state.get("llm_attempts", 0) + 1
    try:
        response = model_with_tools.invoke(
            [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
        )
        if not isinstance(response, AIMessage):
            raise TypeError("LLM returned a non-AIMessage response")
        return {"messages": [response], "llm_attempts": attempts, "llm_error": ""}
    except Exception as exc:
        return {
            "llm_attempts": attempts,
            "llm_error": f"LLM service error ({type(exc).__name__}): {exc}",
        }


def route_after_agent(state: ReviewState) -> str:
    """An Excel review cannot end successfully without a real Tool Call."""
    if state.get("llm_error"):
        return "error"
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    if state.get("llm_attempts", 0) < MAX_LLM_ATTEMPTS:
        return "retry"
    return "no_tool"


def retry_node(state: ReviewState) -> dict[str, Any]:
    """Give the LLM one more opportunity without an infinite loop."""
    if not state.get("requested_file"):
        return {"messages": [HumanMessage(content=(
            "你尚未呼叫工具。請依原始審查目標呼叫適當的標準知識檢索工具，"
            "query 必須逐字複製原始審查目標，不要先提供結果。"
        ))]}
    return {
        "messages": [HumanMessage(content=(
            "你尚未呼叫工具。請依原始審查目標選擇一個適當工具，"
            f"若需審查 Excel，請使用檔案 {state['requested_file']}，不要先提供結果。"
        ))]
    }


def _tool_error(message: str) -> str:
    return json.dumps({"status": "error", "message": message}, ensure_ascii=False)


def bind_standard_lookup_arguments(
    args: dict[str, Any],
    review_goal: str,
    user_sub_queries: list[str] | None = None,
) -> dict[str, Any]:
    """Bind part scope and optional user-provided sub-queries to the user input.

    Recognized forms include ISO 26262-3:2018, Part 3, 第3部分 and 第三部分.
    Multiple explicitly labelled parts cannot be constrained by this tool's
    single-part filter, so reject the ambiguity instead of narrowing silently.
    The original query is preserved exactly; Unicode normalization is for
    parsing the part identifier only.
    """
    goal_for_parsing = unicodedata.normalize("NFKC", review_goal)
    explicit_parts: set[int] = set()

    # ISO 26262-3:2018, ISO-26262-3-2018. The 4-digit edition alone
    # (ISO 26262-2018) is deliberately not interpreted as a part number.
    for match in re.finditer(
        r"(?<![A-Za-z0-9_])ISO\s*[- ]?\s*26262\s*[-–—]\s*(\d{1,2})(?!\d)",
        goal_for_parsing, re.IGNORECASE,
    ):
        explicit_parts.add(int(match.group(1)))

    # Part 3, ISO 26262 Part 3, Parts 3 and 4, Part 3、4.
    for match in re.finditer(
        r"(?<![A-Za-z0-9_])Parts?\s*[-:]?\s*(\d+(?:\s*(?:,|、|和|與|及|and|&|/)\s*\d+)*)"
        r"(?![0-9A-Za-z]|\.\d)",
        goal_for_parsing, re.IGNORECASE,
    ):
        explicit_parts.update(int(number) for number in re.findall(r"\d+", match.group(1)))

    chinese_numbers = {
        "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
        "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12,
    }
    for match in re.finditer(
        r"第\s*(\d+|十二|十一|十|[一二三四五六七八九])\s*(?:部分|分冊)",
        goal_for_parsing,
    ):
        number = match.group(1)
        explicit_parts.add(chinese_numbers[number] if number in chinese_numbers else int(number))

    if len(explicit_parts) > 1:
        raise ValueError(
            "Multiple ISO parts explicitly referenced; "
            "the current lookup supports one explicit part filter. "
            "Please query each part separately."
        )

    bound = {"query": review_goal}
    if user_sub_queries is not None:
        if (
            not isinstance(user_sub_queries, list)
            or len(user_sub_queries) != 2
            or any(not isinstance(q, str) or not q.strip() for q in user_sub_queries)
        ):
            raise ValueError(
                "Provide both REVIEW_SUB_QUERY_1 and REVIEW_SUB_QUERY_2 "
                "as non-empty questions, or omit both."
            )
        normalized = [
            " ".join(unicodedata.normalize("NFKC", q).split()).casefold()
            for q in user_sub_queries
        ]
        if normalized[0] == normalized[1]:
            raise ValueError("User-supplied sub-queries must be distinct")
        # The explicit user input takes priority over model-generated arguments.
        bound["sub_queries"] = [q.strip() for q in user_sub_queries]
    elif "sub_queries" in args:
        bound["sub_queries"] = args["sub_queries"]
    if explicit_parts:
        # Keep explicit unsupported parts as integers; the lookup/manifest
        # validation must reject them. Do not replace them with indexed parts.
        bound["part"] = next(iter(explicit_parts))
    return bound


def tool_node(state: ReviewState) -> dict[str, Any]:
    """Execute only the requested Tool, and never silently change its filename."""
    calls = getattr(state["messages"][-1], "tool_calls", None) or []
    replies: list[ToolMessage] = []
    bound_tool_arguments: dict[str, Any] = {}
    multiple = len(calls) != 1
    if not calls:
        return {"messages": [ToolMessage(
            content=_tool_error("No tool call was supplied"),
            tool_call_id="missing-tool-call-id",
        )]}

    for call in calls:
        call_id = call.get("id") or "missing-tool-call-id"
        name = call.get("name")
        args = call.get("args")
        try:
            if multiple:
                result = _tool_error("Exactly one Tool Call is required")
            elif not isinstance(name, str) or name not in TOOLS:
                result = _tool_error(f"Unknown tool: {name}")
            elif not isinstance(args, dict):
                result = _tool_error("Tool arguments must be an object")
            elif name == "standard_lookup":
                if set(args) - {"query", "part", "sub_queries"}:
                    result = _tool_error("Unexpected standard_lookup argument")
                elif not isinstance(args.get("query"), str) or not args["query"].strip():
                    result = _tool_error("Tool query must be a non-empty string")
                elif (not isinstance(state.get("review_goal"), str) or
                      not state["review_goal"].strip()):
                    result = _tool_error("Original REVIEW_GOAL is missing or empty")
                else:
                    # The model selects the tool and optional sub-queries.
                    # The original user goal is authoritative; never search
                    # using a copied wrapper prompt or a model-altered query.
                    supplied_sub_queries = [
                        state.get("review_sub_query_1", ""),
                        state.get("review_sub_query_2", ""),
                    ]
                    bound_tool_arguments = bind_standard_lookup_arguments(
                        args,
                        state["review_goal"],
                        supplied_sub_queries if any(supplied_sub_queries) else None,
                    )
                    result = TOOLS[name].invoke(bound_tool_arguments)
            elif not isinstance(args.get("file_path"), str):
                result = _tool_error("Tool argument file_path must be a string")
            elif args["file_path"] != state["requested_file"]:
                result = _tool_error(
                    "Tool filename does not match the requested REVIEW_FILE"
                )
            else:
                # LangChain @tool accepts a dictionary of validated inputs.
                result = TOOLS[name].invoke({"file_path": args["file_path"]})
        except Exception as exc:
            result = _tool_error(f"Tool invocation error ({type(exc).__name__}): {exc}")
        replies.append(ToolMessage(content=result, tool_call_id=call_id))
    return {
        "messages": replies,
        "selected_tool": calls[0].get("name", "") if len(calls) == 1 else "",
        "bound_tool_arguments": bound_tool_arguments,
    }


def latest_tool_observations(state: ReviewState) -> list[dict[str, Any]]:
    """Read the most recent contiguous ToolMessage batch."""
    observations: list[dict[str, Any]] = []
    for message in reversed(state["messages"]):
        if not isinstance(message, ToolMessage):
            break
        try:
            decoded = json.loads(message.content)
            if not isinstance(decoded, dict):
                raise ValueError("Tool response must be a JSON object")
        except (ValueError, TypeError):
            decoded = {"status": "error", "message": "Invalid tool response JSON"}
        observations.append(decoded)
    return list(reversed(observations))


def _valid_success(value: dict[str, Any], selected_tool: str) -> bool:
    """Fail closed on malformed or inconsistent success observations."""
    if selected_tool == "standard_lookup":
        return valid_lookup_success(value)
    if selected_tool not in SUMMARY_KEYS:
        return False
    summary, issues = value.get("summary"), value.get("issues")
    if not isinstance(summary, dict) or not isinstance(issues, list):
        return False
    try:
        if summary.get("issue_count") != len(issues):
            return False
        if any(type(summary.get(key)) is not int or summary[key] < 0
               for key in SUMMARY_KEYS[selected_tool]):
            return False
        for issue in issues:
            if not isinstance(issue, dict):
                return False
            if not isinstance(issue.get("type"), str) or not issue["type"]:
                return False
            if selected_tool == "evidence_check" and issue.get("sheet") not in ("TSR", "Evidence"):
                return False
            if not isinstance(issue.get("requirement"), str):
                return False
            if type(issue.get("row")) is not int or issue["row"] < 2:
                return False
        return True
    except (TypeError, KeyError, ValueError):
        return False


def decision_node(state: ReviewState) -> dict[str, Any]:
    """Second Agent Decision: inspect actual Observation, not model guesses."""
    observations = latest_tool_observations(state)
    if len(observations) == 1 and observations[0].get("status") == "success" \
            and _valid_success(observations[0], state.get("selected_tool", "")):
        is_rag = state.get("selected_tool") == "standard_lookup"
        return {
            "verified_result": observations[0],
            "tool_decision": {
                "status": "success",
                "next_node": "rag_answer" if is_rag else "finalize",
                "reason": (
                    "Valid retrieval observation; generate a source-constrained reference answer."
                    if is_rag else
                    "Valid Tool Observation; produce an evidence-based final result."
                ),
            },
        }

    if not observations:
        reason = "No Tool Observation was returned"
    elif any(o.get("status") == "error" for o in observations):
        reason = "；".join(
            str(o.get("message") or "Unknown tool error")
            for o in observations if o.get("status") == "error"
        )
    else:
        reason = "Invalid or inconsistent Tool Observation"

    return {
        "tool_decision": {
            "status": "error",
            "next_node": "error",
            "reason": reason,
        },
    }


def route_after_decision(state: ReviewState) -> str:
    return str(state["tool_decision"]["next_node"])


def rag_answer_node(state: ReviewState) -> dict[str, Any]:
    """Generate a review draft only after a validated retrieval observation."""
    started = time.perf_counter()
    generation: dict[str, Any] = {
        "status": "error",
        "next_node": "error",
        "citation_id_validation": "not_applicable",
    }
    diagnostics: dict[str, Any] = {}

    try:
        from tools.rag_answer import (
            PROMPT_VERSION,
            generate_grounded_answer,
            render_grounded_answer,
        )

        result = state["verified_result"]
        if state.get("selected_tool") != "standard_lookup" or not valid_lookup_success(result):
            raise ValueError("Invalid retrieval observation")

        generation["prompt_version"] = PROMPT_VERSION
        query = result["summary"]["query"]
        sources = result["sources"]
        answer = generate_grounded_answer(query, sources, diagnostics)

        if answer.answer_status == "insufficient":
            generation["status"] = "insufficient"
            generation["reason"] = "The model reported insufficient evidence for a supported answer."
        else:
            text = render_grounded_answer(answer, sources)
            generation.update({
                "status": "answered",
                "next_node": "finalize",
                "citation_id_validation": "PASS",
                "manual_semantic_review": "PENDING",
                "reason": "Citation IDs verified; technical content requires human review.",
                "generation_seconds": round(time.perf_counter() - started, 3),
                "diagnostics": diagnostics,
            })
            return {"rag_generation": generation, "rag_answer_text": text}

    except Exception as exc:
        # Do not print raw prompt, model response, or licensed evidence on failure.
        generation["reason"] = f"RAG answer generation failed ({type(exc).__name__})."

    generation["generation_seconds"] = round(time.perf_counter() - started, 3)
    generation["diagnostics"] = diagnostics
    return {"rag_generation": generation, "rag_answer_text": ""}


def route_after_rag_answer(state: ReviewState) -> str:
    generation = state.get("rag_generation", {})
    if generation.get("status") == "answered" and state.get("rag_answer_text"):
        return "finalize"
    return "error"


def finalize_node(state: ReviewState) -> dict[str, Any]:
    """Render validated Excel facts or the explicitly unverified RAG reference draft."""
    result = state["verified_result"]
    selected = state["selected_tool"]
    if selected == "standard_lookup":
        if route_after_rag_answer(state) != "finalize":
            raise ValueError("RAG answer is not ready")
        return {"messages": [AIMessage(content=state["rag_answer_text"])]}
    summary = result["summary"]
    issues = result["issues"]
    if selected == "evidence_check":
        lines = ["TSR 驗證證據紀錄檢查已完成（工具執行成功）。",
                 f"TSR：{summary['TSR_count']} 筆；Evidence：{summary['Evidence_count']} 筆。"]
    else:
        lines = ["SG／FSR／TSR 結構化追溯性檢查已完成（工具執行成功）。",
                 f"SG：{summary['SG_count']} 筆；FSR：{summary['FSR_count']} 筆；TSR：{summary['TSR_count']} 筆。"]
    if issues:
        lines.append(f"發現 {len(issues)} 項問題：")
        for issue in issues:
            sheet = f"{issue['sheet']} 工作表，" if selected == "evidence_check" else ""
            lines.append(f"- {issue['type']}：{issue['requirement']}（{sheet}Excel 第 {issue['row']} 列）。")
    else:
        lines.append("未發現本工具可檢查的問題。")
    lines.append("注意：僅檢查模擬 Excel 紀錄，不證明測試實際執行，也不判定 ISO 26262 符合性。")
    return {"messages": [AIMessage(content="\n".join(lines))]}


def no_tool_node(state: ReviewState) -> dict[str, Any]:
    if not state.get("requested_file"):
        return {"messages": [AIMessage(content=(
            "本次標準知識檢索無法完成：LLM 未呼叫適當工具，"
            "沒有可靠來源，不能判定 ISO 26262 符合性。"
        ))]}
    return {"messages": [AIMessage(content=(
        "本次文件審查無法完成：LLM 經有限次嘗試後仍未呼叫 "
        "適當工具，沒有取得任何 Excel 檢查結果。\n"
        "無法判定審查結果或 ISO 26262 符合性。"
    ))]}


def error_node(state: ReviewState) -> dict[str, Any]:
    """Program-generated error answer, not another LLM hallucination."""
    generation = state.get("rag_generation", {})
    if generation:
        result = state.get("verified_result", {})
        sources = render_lookup_sources(result) if valid_lookup_success(result) else ""
        return {"messages": [AIMessage(content=(
            "本次標準知識檢索未能生成可接受的技術解說。\n"
            f"原因：{generation.get('reason', 'Unknown generation error')}\n"
            "不能以本次結果判定 ISO 26262 符合性。\n"
            + sources
        ))]}
    reason = state.get("llm_error") or state.get("tool_decision", {}).get(
        "reason", "Unknown Agent error"
    )
    return {"messages": [AIMessage(content=(
        "本次文件審查無法完成。\n"
        f"錯誤原因：{reason}\n"
        "請確認檔案、模型服務或工具輸入後重新執行。\n"
        "沒有可靠的檢查結果，不能判定追溯性或 ISO 26262 符合性。"
    ))]}


# StateGraph defines the workflow explicitly; no open-ended ReAct loop.
builder = StateGraph(ReviewState)
builder.add_node("agent", agent_node)
builder.add_node("retry", retry_node)
builder.add_node("tools", tool_node)
builder.add_node("decision", decision_node)
builder.add_node("rag_answer", rag_answer_node)
builder.add_node("finalize", finalize_node)
builder.add_node("no_tool", no_tool_node)
builder.add_node("error", error_node)

builder.add_edge(START, "agent")
builder.add_conditional_edges(
    "agent",
    route_after_agent,
    {"tools": "tools", "retry": "retry", "no_tool": "no_tool", "error": "error"},
)
builder.add_edge("retry", "agent")
builder.add_edge("tools", "decision")
builder.add_conditional_edges(
    "decision", route_after_decision,
    {"finalize": "finalize", "rag_answer": "rag_answer", "error": "error"},
)
builder.add_conditional_edges(
    "rag_answer", route_after_rag_answer,
    {"finalize": "finalize", "error": "error"},
)
for terminal_node in ("finalize", "no_tool", "error"):
    builder.add_edge(terminal_node, END)

graph = builder.compile()


def main() -> None:
    file_name = os.getenv("REVIEW_FILE", "safety_requirements.xlsx")
    goal = os.getenv("REVIEW_GOAL", "檢查 SG、FSR、TSR 的追溯關係。")
    sub_query_1 = os.getenv("REVIEW_SUB_QUERY_1", "")
    sub_query_2 = os.getenv("REVIEW_SUB_QUERY_2", "")
    if file_name:
        question = f"檔案：{file_name}。審查目標：{goal} 請列出問題與 Excel 列號；若無法完成請回報錯誤。"
    else:
        question = f"審查目標：{goal} 請檢索相關 ISO 26262 文件來源；若無法完成請回報錯誤。"
    print("=== User Input ===", flush=True)
    print(question, flush=True)

    initial_state = {
        "messages": [HumanMessage(content=question)],
        "requested_file": file_name,
        "review_goal": goal,
        "review_sub_query_1": sub_query_1,
        "review_sub_query_2": sub_query_2,
        "llm_attempts": 0,
        "llm_error": "",
        "selected_tool": "",
    }
    # CLI contract: only a completed, validated Tool review exits with 0.
    # All errors (including intentionally handled Failure Cases) exit nonzero.
    terminal_node_seen = None
    try:
        for event in graph.stream(
            initial_state,
            config={"recursion_limit": 12},
            stream_mode="updates",
        ):
            for node, update in event.items():
                if node == "retry":
                    print("\n=== Agent Decision (no Tool Call) ===")
                    print("Decision: retry Tool Calling once", flush=True)
                elif node == "agent":
                    for message in update.get("messages", []):
                        if getattr(message, "tool_calls", None):
                            print("\n=== Agent Decision (before Tool Call) ===")
                            print("Decision: call the tool(s) listed below")
                            print("\n=== Tool Call ===")
                            for call in message.tool_calls:
                                print("Tool:", call.get("name"))
                                print("Arguments:", call.get("args"), flush=True)
                    if update.get("llm_error"):
                        print("\n=== Agent Decision (LLM Service Failure) ===")
                        print("Decision: error", flush=True)
                elif node == "tools":
                    if update.get("bound_tool_arguments"):
                        print("\n=== Bound Tool Arguments ===")
                        print("Query Source: REVIEW_GOAL")
                        print(
                            "Part Source:",
                            "REVIEW_GOAL" if "part" in update["bound_tool_arguments"]
                            else "none (no explicit recognized part)",
                        )
                        if update["bound_tool_arguments"].get("sub_queries"):
                            sub_query_source = (
                                "REVIEW_SUB_QUERY_1/REVIEW_SUB_QUERY_2"
                                if sub_query_1 or sub_query_2 else "LLM"
                            )
                        else:
                            sub_query_source = "none"
                        print("Sub-query Source:", sub_query_source)
                        print("Arguments:", update["bound_tool_arguments"], flush=True)
                    for message in update.get("messages", []):
                        print("\n=== Observation ===")
                        content = message.content
                        if update.get("selected_tool") == "standard_lookup":
                            content = lookup_observation_for_log(content)
                        print(content, flush=True)
                elif node == "decision":
                    decision = update["tool_decision"]
                    print("\n=== Agent Decision (after Observation) ===")
                    print("Observation Status:", decision["status"])
                    print("Next Node:", decision["next_node"])
                    print("Reason:", decision["reason"], flush=True)
                elif node == "rag_answer":
                    generation = update["rag_generation"]
                    print("\n=== RAG Generation ===")
                    print("Answer Status:", generation["status"])
                    print("Prompt Version:", generation.get("prompt_version", "unknown"))
                    print("Generation seconds:", generation["generation_seconds"])
                    print("Citation ID validation:", generation["citation_id_validation"])
                    print("Generation diagnostics:", generation.get("diagnostics", {}))
                    if generation["status"] == "answered":
                        print("Manual semantic review: PENDING")
                    print("Next Node:", generation["next_node"])
                    print("Reason:", generation.get("reason", ""), flush=True)
                elif node in ("finalize", "error", "no_tool"):
                    terminal_node_seen = node
                    for message in update.get("messages", []):
                        print("\n=== Final Answer ===")
                        print(message.content, flush=True)
    except Exception as exc:
        # A clear CLI-level fallback for graph/runtime failures.
        print("\n=== Final Answer ===")
        print(f"Agent workflow error ({type(exc).__name__}): {exc}")
        print("沒有可靠的審查結果，不能判定 ISO 26262 符合性。", flush=True)
        raise SystemExit(1) from None

    if terminal_node_seen != "finalize":
        if terminal_node_seen is None:
            print("\n=== Final Answer ===")
            print("Agent workflow ended without a verified final result.", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
