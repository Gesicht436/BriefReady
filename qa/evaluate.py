import json
import sys
from pathlib import Path

from briefready_ai.rules_fallback import extract_with_rules
from app.domain.gate import apply_gate

ROOT = Path(__file__).parent
REQUEST_DIR = ROOT / "test-requests"


def main() -> int:
    expected_total = 0
    found_total = 0
    status_mismatches = 0
    false_confirmed = 0
    missing_field_count = 0
    false_confirmed_cases: list[str] = []
    missed_expected_cases: list[str] = []

    for path in sorted(REQUEST_DIR.glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        expected = case["expected"]
        missing_field_count += len(case.get("missing_fields", []))
        actual = [
            apply_gate(case["request"], candidate)
            for candidate in extract_with_rules(case["request"])
        ]
        unmatched = list(actual)

        for expected_point in expected:
            expected_total += 1
            match = next(
                (
                    point
                    for point in unmatched
                    if point.category == expected_point["category"]
                    and point.quote == expected_point["quote"]
                ),
                None,
            )
            if match is None:
                missed_expected_cases.append(
                    f"{path.name}: expected {expected_point['category']} from {expected_point['quote']!r}"
                )
                continue

            found_total += 1
            unmatched.remove(match)
            if match.status != expected_point["status"]:
                status_mismatches += 1
            if match.status == "confirmed" and expected_point["status"] != "confirmed":
                false_confirmed += 1
                false_confirmed_cases.append(
                    f"{path.name}: {match.category} {match.text!r} from {match.quote!r} "
                    f"was expected {expected_point['status']}"
                )

        for point in unmatched:
            if point.status == "confirmed":
                false_confirmed += 1
                false_confirmed_cases.append(
                    f"{path.name}: unlisted {point.category} {point.text!r} from {point.quote!r}"
                )

    recall = found_total / expected_total if expected_total else 0
    print(f"Made-up requests: {len(list(REQUEST_DIR.glob('*.json')))}")
    print(f"Expected points found: {found_total}/{expected_total} ({recall:.1%})")
    print(f"Status mismatches: {status_mismatches}")
    print(f"Wrong Confirmed points: {false_confirmed}")
    for case in false_confirmed_cases:
        print(f"  - {case}")
    print(f"Expected points not found: {expected_total - found_total}")
    for case in missed_expected_cases:
        print(f"  - {case}")
    print(f"Explicitly missing fields represented: {missing_field_count}")
    print("Evaluation covers the rules-only fallback and this synthetic set only.")

    return 0 if recall >= 0.85 and false_confirmed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())