
import hashlib
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field


router = APIRouter(tags=["MCQ Assessment"])


class MCQAnswer(BaseModel):
    id: str
    option_id: str = ""


class MCQSubmission(BaseModel):
    answers: list[MCQAnswer] = Field(default_factory=list)


def node_label(node):
    kind = str(node.get("kind", "")).lower()
    name = node.get("name") or node.get("id", "Unknown")
    file_path = node.get("file_path", "")

    if kind in {"module", "file"}:
        return file_path or name

    if file_path:
        return f"{file_path.split('/')[-1]}.{name}"

    return name


def stable_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_assessment(graph, limit=10):
    nodes = {
        node["id"]: node
        for node in graph.get("nodes", [])
        if node.get("id")
    }

    targets_by_kind = defaultdict(set)
    relationships = []

    for edge in graph.get("edges", []):
        source_id = edge.get("source")
        target_id = edge.get("target")
        edge_kind = str(edge.get("kind", "")).lower()

        if source_id not in nodes or target_id not in nodes:
            continue

        if edge_kind in {"call", "calls"}:
            targets_by_kind["call"].add(target_id)
            relationships.append((source_id, target_id, "call"))

        elif edge_kind in {"import", "imports"}:
            targets_by_kind["import"].add(target_id)
            relationships.append((source_id, target_id, "import"))

    relationships = sorted(set(relationships))

    questions = []

    for source_id, target_id, relation in relationships:
        source = nodes[source_id]
        target = nodes[target_id]

        correct_label = node_label(target)

        distractors = sorted(
            {
                node_label(nodes[candidate_id])
                for candidate_id in targets_by_kind[relation]
                if candidate_id != target_id
                and node_label(nodes[candidate_id]) != correct_label
            }
        )

        # Four distinct choices are required.
        if len(distractors) < 3:
            continue

        seed = f"{source_id}|{target_id}|{relation}"
        offset = int(stable_hash(seed)[:8], 16) % len(distractors)

        rotated = distractors[offset:] + distractors[:offset]
        selected = rotated[:3]

        options = [
            {"id": "A", "text": correct_label},
            *[
                {"id": option_id, "text": label}
                for option_id, label in zip(
                    ["B", "C", "D"],
                    selected,
                )
            ],
        ]

        # Stable option order, with no visible indication of correctness.
        order_seed = int(stable_hash(seed + "|options")[:8], 16)
        shift = order_seed % 4
        options = options[shift:] + options[:shift]

        correct_option_id = next(
            option["id"]
            for option in options
            if option["text"] == correct_label
        )

        if relation == "call":
            question_text = (
                f"According to the repository dependency graph, "
                f"which function is directly called by "
                f"{node_label(source)}?"
            )
            explanation = (
                f"The graph contains a direct call relationship from "
                f"{node_label(source)} to {correct_label}."
            )
        else:
            question_text = (
                f"According to the repository dependency graph, "
                f"which file is directly imported by "
                f"{node_label(source)}?"
            )
            explanation = (
                f"The graph contains a direct import relationship from "
                f"{node_label(source)} to {correct_label}."
            )

        questions.append({
            "id": "MCQ-" + stable_hash(seed)[:12],
            "question": question_text,
            "options": options,
            "correct_option_id": correct_option_id,
            "correct_answer": correct_label,
            "explanation": explanation,
            "relationship": relation,
            "evidence": {
                "source": source_id,
                "target": target_id,
                "kind": relation,
            },
        })

    questions.sort(key=lambda item: item["id"])

    return questions[:limit]


def public_question(question):
    return {
        "id": question["id"],
        "question": question["question"],
        "options": question["options"],
        "relationship": question["relationship"],
    }


@router.get("/api/mcq/questions")
def get_mcq_questions(request: Request):
    graph = request.app.state.mcq_graph_provider()
    questions = build_assessment(graph)

    if not questions:
        raise HTTPException(
            400,
            "Not enough distinct graph relationships to generate MCQs. "
            "A relationship needs at least three valid distractor options.",
        )

    return {
        "total": len(questions),
        "questions": [public_question(q) for q in questions],
    }


@router.post("/api/mcq/submit")
def submit_mcq_assessment(
    submission: MCQSubmission,
    request: Request,
):
    graph = request.app.state.mcq_graph_provider()
    questions = build_assessment(graph)

    if not questions:
        raise HTTPException(400, "No MCQ assessment is available.")

    question_index = {q["id"]: q for q in questions}
    submitted_ids = [answer.id for answer in submission.answers]

    if len(submitted_ids) != len(set(submitted_ids)):
        raise HTTPException(400, "Duplicate question answers were submitted.")

    unknown_ids = set(submitted_ids) - set(question_index)

    if unknown_ids:
        raise HTTPException(
            400,
            f"Unknown question IDs: {sorted(unknown_ids)}",
        )

    answer_index = {
        answer.id: answer.option_id
        for answer in submission.answers
    }

    results = []
    score = 0

    for question in questions:
        selected_id = answer_index.get(question["id"], "")
        valid_options = {
            option["id"]: option["text"]
            for option in question["options"]
        }

        if selected_id and selected_id not in valid_options:
            raise HTTPException(
                400,
                f"Invalid option for question {question['id']}.",
            )

        correct = selected_id == question["correct_option_id"]

        if correct:
            score += 1

        results.append({
            "id": question["id"],
            "question": question["question"],
            "selected_option_id": selected_id or None,
            "selected_answer": valid_options.get(selected_id),
            "correct_option_id": question["correct_option_id"],
            "correct_answer": question["correct_answer"],
            "is_correct": correct,
            "explanation": question["explanation"],
            "evidence": question["evidence"],
        })

    total = len(questions)

    report = {
        "assessment_type": "mcq",
        "score": score,
        "total": total,
        "percentage": round(score / total * 100, 2),
        "correct": score,
        "incorrect": total - score,
        "unanswered": total - len(submission.answers),
        "results": results,
    }

    report_path_provider = getattr(
        request.app.state,
        "mcq_report_path_provider",
        None,
    )

    if report_path_provider:
        from extractor.server import save_json

        save_json(report, report_path_provider())

    return {
        "status": "scored",
        "report": report,
    }
