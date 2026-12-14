
import argparse
import json
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DEFAULT_INPUT = ROOT / "questions" / "quality_candidates.json"
DEFAULT_OUTPUT = ROOT / "questions" / "final_question_bank.json"
DEFAULT_REPORT = ROOT / "output" / "question_bank_report.json"

FAMILY_ORDER = [
    "impact",
    "edge_traversal",
    "negative_space",
]


def candidate_root(candidate):
    return candidate.get("quality_root")


def is_transitive(candidate):
    question = candidate.get("question", "").lower()

    return (
        "transitive" in question
        or "indirect" in question
    )


def deduplicate_candidates(candidates):
    """
    Keep the strongest candidate for each family/root combination.

    Direct and transitive questions about the same root and family
    are treated as near-duplicates.
    """

    groups = defaultdict(list)
    rejected = []

    for candidate in candidates:
        family = candidate.get("family")
        root = candidate_root(candidate)

        if family not in FAMILY_ORDER:
            rejected.append({
                "id": candidate.get("id", "UNKNOWN"),
                "reason": "invalid_family",
            })
            continue

        if not root:
            rejected.append({
                "id": candidate.get("id", "UNKNOWN"),
                "reason": "missing_quality_root",
            })
            continue

        key = (family, root)
        groups[key].append(candidate)

    retained = []

    for key, group in groups.items():
        ranked = sorted(
            group,
            key=lambda item: (
                -item.get("quality_score", 0),
                -int(is_transitive(item)),
                -len(item.get("expected_edges", [])),
                item.get("id", ""),
            ),
        )

        retained.append(ranked[0])

        for duplicate in ranked[1:]:
            rejected.append({
                "id": duplicate.get("id", "UNKNOWN"),
                "reason": "near_duplicate_same_family_and_root",
                "retained_id": ranked[0].get("id"),
            })

    return retained, rejected


def select_diverse_questions(candidates, limit=10):
    """
    Select questions round-robin across families.

    Prefer unused roots across the entire selected bank.
    If the limit cannot otherwise be reached, a second pass
    allows root reuse.
    """

    buckets = {
        family: sorted(
            [
                candidate
                for candidate in candidates
                if candidate["family"] == family
            ],
            key=lambda item: (
                -item.get("quality_score", 0),
                item.get("quality_root", ""),
                item.get("id", ""),
            ),
        )
        for family in FAMILY_ORDER
    }

    selected = []
    used_ids = set()
    used_roots = set()

    # First pass: maximize root diversity.
    while len(selected) < limit:
        added = False

        for family in FAMILY_ORDER:
            available = [
                candidate
                for candidate in buckets[family]
                if candidate.get("id") not in used_ids
                and candidate.get("quality_root") not in used_roots
            ]

            if not available:
                continue

            chosen = available[0]

            selected.append(chosen)
            used_ids.add(chosen.get("id"))
            used_roots.add(chosen.get("quality_root"))
            added = True

            if len(selected) >= limit:
                break

        if not added:
            break

    # Second pass: fill remaining places if necessary.
    while len(selected) < limit:
        added = False

        for family in FAMILY_ORDER:
            available = [
                candidate
                for candidate in buckets[family]
                if candidate.get("id") not in used_ids
            ]

            if not available:
                continue

            chosen = available[0]

            selected.append(chosen)
            used_ids.add(chosen.get("id"))
            added = True

            if len(selected) >= limit:
                break

        if not added:
            break

    return selected


def build_report(
    input_candidates,
    deduplicated,
    selected,
    rejected,
    limit,
):
    family_counts = {
        family: sum(
            item["family"] == family
            for item in selected
        )
        for family in FAMILY_ORDER
    }

    return {
        "input_candidates": len(input_candidates),
        "after_deduplication": len(deduplicated),
        "near_duplicates_or_invalid": len(rejected),
        "selected_questions": len(selected),
        "requested_limit": limit,
        "unique_roots_selected": len({
            item["quality_root"]
            for item in selected
        }),
        "family_counts": family_counts,
        "selected": [
            {
                "id": item["id"],
                "family": item["family"],
                "root": item["quality_root"],
                "quality_score": item["quality_score"],
                "transitive": is_transitive(item),
            }
            for item in selected
        ],
        "rejections": rejected,
    }


def save_json(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(
        description="Finalize a diverse repository comprehension question bank."
    )

    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--report", default=str(DEFAULT_REPORT))
    parser.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be a positive integer.")

    with Path(args.input).open(
        "r",
        encoding="utf-8-sig",
    ) as file:
        candidates = json.load(file)

    if not isinstance(candidates, list):
        parser.error("Input must contain a JSON list of questions.")

    deduplicated, rejected = deduplicate_candidates(candidates)

    selected = select_diverse_questions(
        deduplicated,
        limit=args.limit,
    )

    report = build_report(
        candidates,
        deduplicated,
        selected,
        rejected,
        args.limit,
    )

    save_json(selected, args.output)
    save_json(report, args.report)

    print("QUESTION BANK FINALIZATION COMPLETE")
    print(f"Input candidates: {len(candidates)}")
    print(f"After deduplication: {len(deduplicated)}")
    print(f"Duplicates/invalid: {len(rejected)}")
    print(f"Final questions: {len(selected)}")
    print(f"Unique roots: {report['unique_roots_selected']}")

    print("\nFAMILY COUNTS:")
    for family, count in report["family_counts"].items():
        print(f"{family}: {count}")

    print("\nOUTPUT FILES:")
    print(args.output)
    print(args.report)


if __name__ == "__main__":
    main()
