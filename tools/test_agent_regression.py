
import os
import sys
import json
import subprocess
from pathlib import Path


BASELINE_AGENT = "/app/agent.py"
UPDATED_AGENT = "/app/agent_assignment4.py"

TEST_CASES = [
    {
        "id": "REG-TC01",
        "file": "safety_requirements.xlsx",
        "goal": "檢查 SG、FSR、TSR 的追溯關係。",
        "expected_tool": "traceability_check"
    },
    {
        "id": "REG-TC02",
        "file": "a3_tc06.xlsx",
        "goal": (
            "請檢查技術安全需求的驗證證據完整性、"
            "測試案例與測試結果。"
        ),
        "expected_tool": "evidence_check"
    }
]


def run_agent(agent_path, case):
    env = os.environ.copy()

    env["REVIEW_FILE"] = case["file"]
    env["REVIEW_GOAL"] = case["goal"]
    env["PYTHONIOENCODING"] = "utf-8"

    process = subprocess.run(
        [sys.executable, agent_path],
        env=env,
        cwd="/app",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300
    )

    lines = process.stdout.splitlines()

    tools = [
        line.removeprefix("Tool: ").strip()
        for line in lines
        if line.startswith("Tool: ")
    ]

    observations = []

    for index, line in enumerate(lines):
        if line == "=== Observation ===":
            if index + 1 < len(lines):
                try:
                    observations.append(
                        json.loads(lines[index + 1])
                    )
                except json.JSONDecodeError:
                    pass

    print(process.stdout)

    if process.stderr:
        print("STDERR:", process.stderr)

    return {
        "exit_code": process.returncode,
        "tools": tools,
        "observations": observations
    }


def main():
    passed = 0

    for case in TEST_CASES:
        print("=" * 60)
        print("Test Case:", case["id"])
        print("Review file:", case["file"])
        print("Expected tool:", case["expected_tool"])

        test_file = Path("/app/test_data") / case["file"]

        if not test_file.is_file():
            raise FileNotFoundError(test_file)

        print("=== Baseline Agent ===")

        baseline = run_agent(
            BASELINE_AGENT,
            case
        )

        print("=== Updated Agent ===")

        updated = run_agent(
            UPDATED_AGENT,
            case
        )

        tool_match = (
            baseline["tools"] == updated["tools"]
            == [case["expected_tool"]]
        )

        observation_match = (
            len(baseline["observations"]) == 1
            and baseline["observations"]
            == updated["observations"]
            and baseline["observations"][0].get("status")
            == "success"
        )

        exit_match = (
            baseline["exit_code"]
            == updated["exit_code"]
            == 0
        )

        success = (
            tool_match
            and observation_match
            and exit_match
        )

        print("Tool match:", tool_match)
        print("Observation match:", observation_match)
        print("Exit code match:", exit_match)
        print("Regression Result:", "PASS" if success else "FAIL")

        if success:
            passed += 1

    print("=" * 60)
    print("Passed:", passed)
    print("Total:", len(TEST_CASES))

    if passed == len(TEST_CASES):
        print("Regression Status: success")
    else:
        print("Regression Status: failed")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
