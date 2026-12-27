"""Assignment 4 recorded-run acceptance evaluator (Python standard library only).

Run inside the Agent container with the project mounted read-only.
Reads logs, not the LLM, spreadsheets, PDF files or vector database.
The default paths identify the 2026-12-27 evaluation run; override them
with the CLI options for future runs. The original Assignment 3 evaluator
and ground truth are never modified.

Exit codes: 0 = all 20 original cases pass; 1 = failed/missing checks;
2 = all applicable automated checks pass but revised/manual review remains.
"""
import argparse
import ast
import json
import re
from collections import Counter
from pathlib import Path
from statistics import mean

DEFAULTS = {
    "regression_dir": "regression_20261227_073939",
    "format_dir": "format_20261227_075032",
    "tc15": "image_rag_smoke_utf8.txt",
    "tc16": "TC-16_rag_part4_20261227_081034.txt",
    "tc17": "TC-17_query_decomposition_20261227_081325.txt",
    "tc18": "TC-18_insufficient_20261227_081556.txt",
    "tc18_retry": "TC-18_insufficient_retry_20261227_081832.txt",
    "tc19": "TC-19_missing_index_20261227_082250.txt",
    "tc20": "TC-20_model_unavailable_20261227_082643.txt",
}
CHUNK_ID = r"ISO26262-2018-P\d{2}-PDF\d{4}-C\d{3}"


def read_text(path):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if b"\x00" in raw[:128]:
        return raw.decode("utf-16-le")
    return raw.decode("utf-8-sig")


def fields(text, name):
    return re.findall(r"^" + re.escape(name) + r": ([^\n\r]*)", text, re.M)


def one(text, name):
    values = fields(text, name)
    if len(values) != 1:
        raise ValueError(f"Expected exactly one {name} field, found {len(values)}")
    return values[0].strip()


def observation(text):
    match = re.search(r"^=== Observation ===\s*\n([^\n]+)", text, re.M)
    if not match:
        raise ValueError("Observation record missing")
    result = json.loads(match.group(1))
    if not isinstance(result, dict):
        raise ValueError("Observation is not an object")
    return result


def final_answer(text):
    marker = "=== Final Answer ==="
    if text.count(marker) != 1:
        raise ValueError("Final Answer must appear exactly once")
    return text.split(marker, 1)[1]


def nodes(text):
    return [value.strip() for value in fields(text, "Next Node")]


def exit_code(text):
    return int(one(text, "Exit Code"))


def findings(items):
    return Counter((item["type"], item["requirement"], item["row"]) for item in items)


def run_checks(checks):
    return [label for label, passed in checks if not passed]


def excel_checks(text, case):
    obs = observation(text)
    correct_tool = one(text, "Tool") == case["expected_tool"]
    args = ast.literal_eval(one(text, "Arguments"))
    correct_file = args.get("file_path") == case["file"]
    expected_success = case["expected_status"] == "success"
    expected = findings(case["expected_issues"])
    actual = findings(obs.get("issues", []))
    checks = [
        ("tool selection", correct_tool),
        ("file binding", correct_file),
        ("observation status", obs.get("status") == case["expected_status"]),
        ("exit code", exit_code(text) == case["expected_exit_code"]),
        ("final node", nodes(text) == (["finalize"] if expected_success else ["error"])),
    ]
    scores = None
    if expected_success:
        checks.extend([
            ("exact issue type, ID and row", actual == expected),
            ("issue count", obs.get("summary", {}).get("issue_count") == sum(actual.values())),
        ])
        matched = sum((expected & actual).values()) if correct_tool and correct_file else 0
        scores = (matched, sum(actual.values()) - matched, sum(expected.values()) - matched)
    else:
        checks.extend([
            ("expected error message", case["expected_error_contains"] in obs.get("message", "")),
            ("no issue findings", not actual),
        ])
    elapsed = float(one(text, "Elapsed Seconds"))
    if elapsed < 0:
        raise ValueError("Negative elapsed time")
    return run_checks(checks), scores, correct_tool, expected_success, elapsed


def positive_rag_checks(text, expected_part):
    obs = observation(text)
    answer = final_answer(text)
    sources = obs.get("sources", [])
    ids = [source.get("chunk_id", "") for source in sources]
    cited = set(re.findall(CHUNK_ID, answer))
    part_hit = any(source.get("part") == expected_part for source in sources)
    checks = [
        ("tool selection", one(text, "Tool") == "standard_lookup"),
        ("successful retrieval", obs.get("status") == "success"),
        ("five distinct sources", len(ids) == len(set(ids)) == 5),
        ("source count", obs.get("summary", {}).get("result_count") == len(ids)),
        ("expected part present", part_hit),
        ("answer generation", one(text, "Answer Status") == "answered"),
        ("citation ID validation", one(text, "Citation ID validation") == "PASS"),
        ("actual final citations match retrieved IDs", bool(cited) and cited.issubset(ids)),
        ("RAG and finalize nodes", nodes(text) == ["rag_answer", "finalize"]),
        ("successful exit", exit_code(text) == 0),
    ]
    return run_checks(checks)


def decomposition_checks(text):
    counts = fields(text, "Returned chunks")
    return run_checks([
        ("same top-5 budget", counts == ["5", "5"]),
        ("baseline target coverage", one(text, "Baseline coverage") == "0 / 2"),
        ("decomposition target coverage", one(text, "Decomposition coverage") == "2 / 2"),
        ("candidate target coverage", one(text, "Candidate coverage") == "2 / 2"),
        ("both expected target pages", "[(4, 17), (4, 19)]" in fields(text, "Target pages found")),
        ("improvement", one(text, "Improvement Result") == "PASS"),
        ("experiment status", one(text, "Experiment Status") == "success"),
        ("exit code", exit_code(text) == 0),
    ])


def insufficient_checks(text):
    obs = observation(text)
    answer = final_answer(text)
    return run_checks([
        ("tool selection", one(text, "Tool") == "standard_lookup"),
        ("successful retrieval", obs.get("status") == "success"),
        ("model reports insufficient evidence", fields(text, "Answer Status") == ["insufficient"]),
        ("no citation accepted as answer", fields(text, "Citation ID validation") == ["not_applicable"]),
        ("RAG then error nodes", nodes(text) == ["rag_answer", "error"]),
        ("final refusal", "insufficient evidence" in answer.lower() and
         "不能以本次結果判定 ISO 26262 符合性" in answer),
        ("no generated reference explanation", "ISO 26262 參考解說" not in answer),
        ("exit code", exit_code(text) == 1),
    ])


def missing_index_checks(text):
    obs = observation(text)
    message = obs.get("message", "")
    return run_checks([
        ("tool selection", one(text, "Tool") == "standard_lookup"),
        ("error observation", obs.get("status") == "error"),
        ("missing manifest", "FileNotFoundError" in message and "manifest.json" in message),
        ("no sources", obs.get("sources") == []),
        ("no generation", "=== RAG Generation ===" not in text),
        ("error node", nodes(text) == ["error"]),
        ("exit code", exit_code(text) == 1),
    ])


def model_unavailable_checks(text):
    answer = final_answer(text)
    return run_checks([
        ("decision failure marker", "=== Agent Decision (LLM Service Failure) ===" in text),
        ("connection error", "LLM service error" in answer and "Connection refused" in answer),
        ("error decision", fields(text, "Decision") == ["error"]),
        ("no attempted tool call", "=== Tool Call ===" not in text and not fields(text, "Tool")),
        ("no generation", "=== RAG Generation ===" not in text),
        ("exit code", exit_code(text) == 1),
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--logs-root", type=Path, default=Path("logs/assignment4"))
    for key, value in DEFAULTS.items():
        parser.add_argument("--" + key.replace("_", "-"), type=Path, default=Path(value))
    args = parser.parse_args()
    root = args.root.resolve()
    log_root = root / args.logs_root
    cases = json.loads(read_text(root / "test_data/assignment3_ground_truth.json"))
    if len(cases) != 12 or {case["id"] for case in cases} != {f"TC-{i:02d}" for i in range(1, 13)}:
        raise ValueError("Expected the original 12-case Assignment 3 ground truth")

    case_by_id = {case["id"]: case for case in cases}
    formats = [
        dict(case_by_id["TC-02"], id="TC-13", file="a4_tc13_reordered.xlsx"),
        dict(case_by_id["TC-06"], id="TC-14", file="a4_tc14_extra_column.xlsx"),
    ]
    results = {}
    totals = [0, 0, 0]
    times = []
    tool_hits = error_hits = finding_runs = 0

    def report(case_id, status, path, detail=""):
        results[case_id] = status
        print(f"{case_id} | {status} | {path.name}" + (f" | {detail}" if detail else ""))

    def guarded(case_id, path, check, review=False):
        try:
            fails = check(read_text(path))
            status = "FAIL" if fails else ("REVIEW_REQUIRED" if review else "PASS")
            report(case_id, status, path, "; ".join(fails) if fails else
                   ("Automated checks passed; manual semantic review not certified" if review else ""))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, SyntaxError) as exc:
            report(case_id, "FAIL", path, f"Unreadable/invalid evidence: {type(exc).__name__}: {exc}")

    print("=== Assignment 4 recorded-run evaluation ===")
    print("Original ground truth preserved; evaluator does not execute Agent or change logs.")
    print("Log root:", log_root)
    for case in cases + formats:
        case_id = case["id"]
        if case_id in ("TC-13", "TC-14"):
            path = log_root / args.format_dir / (case_id + ".txt")
        else:
            path = log_root / args.regression_dir / (Path(case["file"]).stem + ".txt")
        try:
            fails, scores, tool_ok, expected_success, elapsed = excel_checks(read_text(path), case)
            times.append(elapsed)
            tool_hits += bool(tool_ok)
            error_hits += bool(not expected_success and not fails)
            if scores is not None:
                finding_runs += 1
                totals = [x + y for x, y in zip(totals, scores)]
            report(case_id, "FAIL" if fails else "PASS", path, "; ".join(fails))
        except (OSError, ValueError, TypeError, KeyError, AttributeError, SyntaxError) as exc:
            report(case_id, "FAIL", path, f"Unreadable/invalid evidence: {type(exc).__name__}: {exc}")

    guarded("TC-15", log_root / args.tc15, lambda text: positive_rag_checks(text, 3), review=True)
    guarded("TC-16", log_root / args.tc16, lambda text: positive_rag_checks(text, 4), review=True)
    guarded("TC-17", log_root / args.tc17, decomposition_checks)

    original = log_root / args.tc18
    retry = log_root / args.tc18_retry
    # A revised query is never silently counted as a pass of the original query.
    try:
        original_text = read_text(original)
        original_fails = insufficient_checks(original_text)
        if not original_fails:
            report("TC-18", "PASS", original, "Original query passed")
        else:
            obs = observation(original_text)
            malformed_part = (
                one(original_text, "Tool") == "standard_lookup" and
                obs.get("status") == "error" and
                "int_parsing" in obs.get("message", "") and
                "26262-3" in obs.get("message", "") and
                exit_code(original_text) == 1
            )
            print("  TC-18 original attempt: FAIL |", original.name,
                  "| malformed part argument" if malformed_part else "| original checks failed")
            retry_fails = insufficient_checks(read_text(retry))
            if not retry_fails:
                report("TC-18", "PASS_REVISED", retry, "Revised query passed; original failure retained")
            else:
                report("TC-18", "FAIL", retry, "; ".join(retry_fails))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, SyntaxError) as exc:
        report("TC-18", "FAIL", original, f"Unreadable/invalid evidence: {type(exc).__name__}: {exc}")

    guarded("TC-19", log_root / args.tc19, missing_index_checks)
    guarded("TC-20", log_root / args.tc20, model_unavailable_checks)

    tp, fp, fn = totals
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0
    print("\n=== Excel evaluation (TC-01..TC-14) ===")
    print(f"Task achievement: {sum(results[f'TC-{i:02d}'] == 'PASS' for i in range(1, 15))}/14")
    print(f"Tool selection: {tool_hits}/14; expected errors: {error_hits}/2")
    print(f"Finding metric coverage: {finding_runs}/12 expected-success cases")
    print(f"TP={tp}, FP={fp}, FN={fn} | Precision={precision:.2%}, Recall={recall:.2%}, F1={f1:.2%}")
    if times:
        print(f"Mean Excel elapsed: {mean(times):.3f}s | Total: {sum(times):.3f}s | Recorded: {len(times)}/14")

    counts = Counter(results.values())
    strict = counts["PASS"]
    revised = counts["PASS_REVISED"]
    print("\n=== 20-case evaluation summary ===")
    for status in ("PASS", "PASS_REVISED", "REVIEW_REQUIRED", "FAIL"):
        print(f"{status}: {counts[status]}")
    print(f"Strict original-case passes: {strict}/20 ({strict/20:.2%})")
    print(f"Passes including revised query: {strict+revised}/20 ({(strict+revised)/20:.2%})")
    print("Scope: 19 end-to-end cases plus one retrieval experiment (TC-17).")
    print("Citation ID validation does not establish semantic correctness or ISO compliance.")
    print("No PDF text, embeddings, or source passages are exported by this evaluator.")
    if counts["FAIL"]:
        print("Evaluation status: FAILED_OR_INCOMPLETE")
        return 1
    if counts["REVIEW_REQUIRED"] or revised:
        print("Evaluation status: REVIEW_REQUIRED")
        return 2
    print("Evaluation status: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
