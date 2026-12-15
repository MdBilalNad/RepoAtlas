
import copy

from extractor.graph_utils import RepositoryGraph
from extractor.question_generator import generate_candidates
from extractor.quality_gate import (
    evaluate_candidates,
    select_quality_questions,
)
from extractor.question_bank import (
    deduplicate_candidates,
    select_diverse_questions,
)
from extractor.evidence_validator import validate_question_evidence


def empty_result(existing_questions, removed=None):
    return {
        "questions": copy.deepcopy(existing_questions),
        "regenerated": [],
        "removed": removed or [],
        "rejected_candidates": [],
        "rejected_duplicates": [],
        "rejected_evidence": [],
    }


def regenerate_affected_questions(
    corrected_graph,
    existing_questions,
    affected_question_ids,
    limit=None,
):
    """Regenerate affected questions and validate evidence before acceptance."""

    affected_ids = set(affected_question_ids)

    if not affected_ids:
        return empty_result(existing_questions)

    preserved = [
        copy.deepcopy(question)
        for question in existing_questions
        if question.get("id") not in affected_ids
    ]

    removed = [
        question["id"]
        for question in existing_questions
        if question.get("id") in affected_ids
    ]

    replacement_limit = (
        len(removed) if limit is None else max(0, limit)
    )

    if replacement_limit == 0:
        return empty_result(preserved, removed)

    graph = RepositoryGraph(corrected_graph)

    preserved_keys = {
        (
            question.get("family"),
            question.get("quality_root"),
        )
        for question in preserved
    }

    candidates = generate_candidates(graph)

    accepted, rejected = evaluate_candidates(
        candidates,
        graph,
    )

    accepted = [
        candidate
        for candidate in accepted
        if (
            candidate.get("family"),
            candidate.get("quality_root"),
        ) not in preserved_keys
    ]

    quality_questions = select_quality_questions(
        accepted,
        limit=len(accepted),
    )

    unique_questions, rejected_duplicates = (
        deduplicate_candidates(quality_questions)
    )

    ordered_candidates = select_diverse_questions(
        unique_questions,
        limit=len(unique_questions),
    )

    regenerated = []
    rejected_evidence = []

    # Validate candidates before allowing them into the final bank.
    for candidate in ordered_candidates:
        if len(regenerated) >= replacement_limit:
            break

        validation = validate_question_evidence(
            corrected_graph,
            candidate,
        )

        if not validation["valid"]:
            rejected_evidence.append({
                "question_id": candidate.get("id"),
                "quality_root": candidate.get("quality_root"),
                "issues": validation["issues"],
            })
            continue

        regenerated.append(copy.deepcopy(candidate))

    # Avoid reusing IDs, including IDs belonging to removed questions.
    used_ids = {
        question["id"]
        for question in existing_questions
        if question.get("id")
    }

    next_number = 1

    for question in regenerated:
        while f"R{next_number:03d}" in used_ids:
            next_number += 1

        question["id"] = f"R{next_number:03d}"
        used_ids.add(question["id"])
        next_number += 1

    return {
        "questions": preserved + regenerated,
        "regenerated": regenerated,
        "removed": removed,
        "rejected_candidates": rejected,
        "rejected_duplicates": rejected_duplicates,
        "rejected_evidence": rejected_evidence,
    }
