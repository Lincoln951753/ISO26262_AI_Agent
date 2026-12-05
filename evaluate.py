"""Evaluate recorded Assignment 3 runs against the frozen ground truth.
Run from any directory: python evaluate.py (standard library only).
Does not execute the Agent or modify logs.
"""
import json
import re
from collections import Counter
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent


def one(pattern, text):
    matches = re.findall(pattern, text, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError(f'Expected exactly one match: {pattern}; got {len(matches)}')
    return matches[0]


def issues(items):
    return Counter((x['type'], x['requirement'], x['row']) for x in items)


def parse(text):
    observation = json.loads(one(r'^\s*(\{[^\n]*\})\s*$', text))
    return {
        'tool': one(r'^Tool: (\S+)\s*$', text),
        'file': one(r"^Arguments: \{'file_path': '([^']+)'\}\s*$", text),
        'observation': observation,
        'node': one(r'^Next Node: (\S+)\s*$', text),
        'exit': int(one(r'^Exit Code: (\d+)\s*$', text)),
        'seconds': float(one(r'^Elapsed Seconds: ([\d.]+)\s*$', text)),
    }


def evaluate(cases, phase):
    passed = selected = supported_pass = evidence_pass = error_pass = 0
    tp = fp = fn = 0
    times = []
    for case in cases:
        path = ROOT / 'logs' / 'assignment3' / phase / (Path(case['file']).stem + '.txt')
        try:
            run = parse(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError, KeyError) as exc:
            raise SystemExit(f'{path}: {exc}') from exc
        obs = run['observation']
        expected = issues(case['expected_issues'])
        actual = issues(obs.get('issues', []))
        correct_tool = run['tool'] == case['expected_tool']
        selected += correct_tool
        correct_file = run['file'] == case['file']
        success = case['expected_status'] == 'success'
        valid = (correct_tool and correct_file and obs.get('status') == case['expected_status']
                 and run['exit'] == case['expected_exit_code']
                 and run['node'] == ('finalize' if success else 'error'))
        if success:
            valid = valid and actual == expected and obs.get('summary', {}).get('issue_count') == sum(actual.values())
            # Score target findings only; a wrong tool/file cannot earn true positives.
            matched = sum((expected & actual).values()) if correct_tool and correct_file else 0
            tp += matched
            fp += sum(actual.values()) - matched
            fn += sum(expected.values()) - matched
        else:
            valid = valid and case['expected_error_contains'] in obs.get('message', '')
            error_pass += bool(valid)
        if phase == 'before' and not case['before_supported']:
            valid = False
            label = 'UNSUPPORTED'
        else:
            label = 'PASS' if valid else 'FAIL'
        passed += bool(valid)
        if case['before_supported']:
            supported_pass += bool(valid)
        else:
            evidence_pass += bool(valid)
        times.append(run['seconds'])
        print(f"{case['id']} | {run['tool']} | {label} | {run['seconds']:.3f}s")
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0
    print(f'Task achievement: {passed}/{len(cases)} ({passed/len(cases):.2%})')
    print(f'Original tasks: {supported_pass}/{sum(c["before_supported"] for c in cases)}')
    print(f'Evidence tasks: {evidence_pass}/{sum(not c["before_supported"] for c in cases)}')
    print(f'Tool selection: {selected}/{len(cases)} ({selected/len(cases):.2%})' if phase == 'after' else 'Multi-tool selection: N/A (fixed single-tool input)')
    print(f'Expected error handling: {error_pass}/{sum(c["expected_status"] == "error" for c in cases)}')
    print(f'TP={tp}, FP={fp}, FN={fn} | Precision={precision:.2%}, Recall={recall:.2%}, F1={f1:.2%}')
    print(f'Mean elapsed: {mean(times):.3f}s | Total: {sum(times):.3f}s')
    return mean(times)


def main():
    cases = json.loads((ROOT / 'test_data' / 'assignment3_ground_truth.json').read_text(encoding='utf-8-sig'))
    print('=== BEFORE ===')
    before = evaluate(cases, 'before')
    print('\n=== AFTER ===')
    after = evaluate(cases, 'after')
    print(f'\nMean difference: {after-before:+.3f}s ({(after/before-1):+.2%})')
    print('Scope: shared dataset, different input interfaces; coverage comparison, not isolated causal tool-selection experiment.')
    print('Finding metrics exclude expected error cases and include unsupported target findings as FN.')


if __name__ == '__main__':
    main()
