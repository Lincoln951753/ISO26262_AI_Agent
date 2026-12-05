"""Assignment 3: structural review of project-defined TSR evidence records.

Checks spreadsheet records only, not actual test execution or ISO compliance.
Returns {status, summary, issues} or {status, message}.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from openpyxl import load_workbook
from tools.traceability_check import _resolve_input

REQUIRED_COLUMNS = {
    "TSR": ("ID",),
    "Evidence": ("ID", "TSR_ID", "Test_Case", "Result"),
}


def _error(message: str) -> dict[str, Any]:
    return {"status": "error", "message": message}


def evidence_check(file_path: str) -> dict[str, Any]:
    """Inspect TSR IDs and associated verification evidence records."""
    path = _resolve_input(file_path)
    if path is None:
        return _error("Invalid file path: only .xlsx files in test_data are allowed")
    if not path.is_file():
        return _error(f"File not found: {path}")
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            data = {}
            for sheet, required in REQUIRED_COLUMNS.items():
                if sheet not in workbook.sheetnames:
                    return _error(f"Missing sheet: {sheet}")
                iterator = workbook[sheet].iter_rows(values_only=True)
                header = next(iterator, None)
                if header is None:
                    return _error(f"Empty sheet: {sheet}")
                headers = [str(v).strip() if v is not None else "" for v in header]
                missing = [c for c in required if c not in headers]
                if missing:
                    return _error(f"{sheet} missing columns: {missing}")
                duplicated = [c for c in required if headers.count(c) > 1]
                if duplicated:
                    return _error(f"{sheet} duplicate columns: {duplicated}")
                positions = {c: headers.index(c) for c in required}
                records = []
                for row, values in enumerate(iterator, start=2):
                    if not any(v is not None and str(v).strip() for v in values):
                        continue
                    record = {c: str(values[i]).strip() if i < len(values) and values[i] is not None else "" for c, i in positions.items()}
                    record["_row"] = row
                    records.append(record)
                data[sheet] = records

            tsrs, evidence = data["TSR"], data["Evidence"]
            if not tsrs:
                return _error("No TSR requirement data found")
            issues = []

            def add(kind, sheet, record, message):
                issues.append({"type": kind, "sheet": sheet,
                               "requirement": record["ID"] or f"(missing ID, row {record['_row']})",
                               "row": record["_row"], "message": message})

            counts = Counter(r["ID"] for r in tsrs if r["ID"])
            seen_tsr = set()
            for r in tsrs:
                ident = r["ID"]
                if not ident:
                    add("MISSING_TSR_ID", "TSR", r, "TSR ID is empty")
                elif ident in seen_tsr:
                    add("DUPLICATE_TSR_ID", "TSR", r, "TSR ID is duplicated")
                seen_tsr.add(ident)

            seen_evidence, referenced = set(), set()
            for r in evidence:
                ident, target = r["ID"], r["TSR_ID"]
                if not ident:
                    add("MISSING_EVIDENCE_ID", "Evidence", r, "Evidence ID is empty")
                elif ident in seen_evidence:
                    add("DUPLICATE_EVIDENCE_ID", "Evidence", r, "Evidence ID is duplicated")
                seen_evidence.add(ident)
                if not target or target not in counts:
                    add("INVALID_TSR_REFERENCE", "Evidence", r, "Evidence has no valid TSR reference")
                elif counts[target] != 1:
                    add("AMBIGUOUS_TSR_REFERENCE", "Evidence", r, "Evidence refers to a duplicated TSR ID")
                else:
                    referenced.add(target)
                if not r["Test_Case"]:
                    add("MISSING_TEST_CASE", "Evidence", r, "Test case ID is empty")
                result = r["Result"].upper()
                if not result:
                    add("MISSING_TEST_RESULT", "Evidence", r, "Test result is empty")
                elif result == "FAIL":
                    add("FAILED_TEST_RESULT", "Evidence", r, "Recorded test result is FAIL")
                elif result != "PASS":
                    add("INVALID_TEST_RESULT", "Evidence", r, "Expected PASS or FAIL")
            for r in tsrs:
                if counts[r["ID"]] == 1 and r["ID"] not in referenced:
                    add("TSR_WITHOUT_EVIDENCE", "TSR", r, "TSR has no linked evidence record")
            return {"status": "success", "summary": {"TSR_count": len(tsrs), "Evidence_count": len(evidence), "issue_count": len(issues)}, "issues": issues}
        finally:
            workbook.close()
    except Exception as exc:
        return _error(f"Excel parsing failed: {type(exc).__name__}: {exc}")
