
import copy
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from extractor.correction_engine import GraphCorrectionEngine
from extractor.evaluator import evaluate
from extractor.graph_utils import RepositoryGraph
from extractor.language_detector import LanguageDetector
from extractor.mcq_assessment import router as mcq_router
from extractor.quality_gate import evaluate_candidates
from extractor.question_bank import (
    deduplicate_candidates,
    select_diverse_questions,
)
from extractor.question_generator import generate_candidates
from extractor.regeneration_engine import regenerate_affected_questions
from extractor.repository_manager import (
    InvalidRepositoryURLError,
    RepositoryManager,
    RepositoryManagerError,
)
from extractor.universal_parser import UniversalGraphExtractor

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GRAPH_PATH = ROOT / "output" / "graph.json"
DEFAULT_QUESTIONS_PATH = ROOT / "questions" / "final_question_bank.json"

WEB_DIR = ROOT / "web"
STATIC_DIR = WEB_DIR / "static"

app = FastAPI(
    title="RepoAtlas",
    description="Repository comprehension and graph correction system",
    version="1.5.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://repo-atlas-omega.vercel.app",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# One analysis at a time is sufficient for this university-level application.
executor = ThreadPoolExecutor(max_workers=1)

job_lock = threading.Lock()
state_lock = threading.RLock()

# Keep separate records for each analysis job.
jobs = {}
MAX_STORED_JOBS = 30


class CorrectionRequest(BaseModel):
    action: str
    reason: str
    corrected_by: str = "developer"
    source: str | None = None
    target: str | None = None
    edge_id: str | None = None
    kind: str = "call"
    confidence_tier: str = "B"


class RegenerationRequest(BaseModel):
    question_ids: list[str] = Field(default_factory=list)


class RepositoryAnalysisRequest(BaseModel):
    github_url: str


class AnswerItem(BaseModel):
    id: str
    answer: str = ""


class AssessmentSubmission(BaseModel):
    answers: list[AnswerItem]


engine = None
question_bank = []
active_repository = None

active_graph_path = DEFAULT_GRAPH_PATH
active_history_path = ROOT / "output" / "correction_history.json"
active_questions_path = DEFAULT_QUESTIONS_PATH
active_report_path = ROOT / "output" / "assessment_report.json"


def initialize_state():
    global engine, question_bank

    if DEFAULT_GRAPH_PATH.exists():
        engine = GraphCorrectionEngine.from_file(DEFAULT_GRAPH_PATH)
    else:
        engine = GraphCorrectionEngine({
            "nodes": [],
            "edges": [],
            "repo_metadata": {},
        })

    if DEFAULT_QUESTIONS_PATH.exists():
        with DEFAULT_QUESTIONS_PATH.open(
            "r", encoding="utf-8-sig"
        ) as file:
            question_bank = json.load(file)
    else:
        question_bank = []


initialize_state()


def current_graph():
    with state_lock:
        return engine.get_corrected_graph()


def current_questions():
    with state_lock:
        return copy.deepcopy(question_bank)


def get_node_index(graph):
    return {node["id"]: node for node in graph["nodes"]}


def save_json(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")


# MCQ assessment integration.
# The graph provider always returns the currently active corrected graph.
app.state.mcq_graph_provider = current_graph
app.state.mcq_report_path_provider = lambda: active_report_path
app.include_router(mcq_router)


def create_job(job_id):
    jobs[job_id] = {
        "id": job_id,
        "status": "running",
        "stage": "Preparing analysis",
        "message": "Preparing repository analysis.",
        "result": None,
    }

    finished_ids = [
        key for key, value in jobs.items()
        if value["status"] in {"completed", "failed"}
        and key != job_id
    ]

    while len(jobs) > MAX_STORED_JOBS and finished_ids:
        old_id = finished_ids.pop(0)
        jobs.pop(old_id, None)


def update_job(job_id, **changes):
    with job_lock:
        job = jobs.get(job_id)

        if job is not None:
            job.update(changes)


def get_job_copy(job_id):
    with job_lock:
        job = jobs.get(job_id)
        return copy.deepcopy(job) if job else None


def run_repository_analysis(job_id, github_url):
    global engine
    global question_bank
    global active_repository
    global active_graph_path
    global active_history_path
    global active_questions_path
    global active_report_path

    try:
        update_job(
            job_id,
            stage="Cloning repository",
            message="Downloading the public GitHub repository or checking its existing workspace.",
        )

        manager = RepositoryManager()
        clone = manager.clone_public_repository(github_url)
        repository_path = Path(clone["local_path"])

        update_job(
            job_id,
            stage="Detecting languages",
            message="Scanning source files and identifying supported languages.",
        )

        detection = LanguageDetector().detect_repository(repository_path)

        if detection["total_supported_files"] == 0:
            raise ValueError(
                "No supported source files were found. "
                "Supported languages: Python, JavaScript, TypeScript, "
                "Java, C, C++, Go and Rust."
            )

        metadata = {
            "name": clone["repository"],
            "owner": clone["owner"],
            "repository": clone["repository"],
            "full_name": f'{clone["owner"]}/{clone["repository"]}',
            "repository_id": clone["repository_id"],
            "clone_url": clone["clone_url"],
            "commit_sha": clone["commit_sha"],
            "reused_workspace": clone.get("reused_workspace", False),
            "language_counts": detection["language_counts"],
            "supported_file_count": detection["total_supported_files"],
            "unsupported_file_count": len(detection["unsupported_files"]),
            "ambiguous_file_count": len(detection["ambiguous_files"]),
        }

        update_job(
            job_id,
            stage="Building dependency graph",
            message="Parsing source files and resolving relationships.",
        )

        extracted_graph = UniversalGraphExtractor().extract(
            repository_path,
            metadata=metadata,
        )
        graph_data = extracted_graph.to_dict()

        if not graph_data["nodes"]:
            raise ValueError(
                "Source files were found, but no graph nodes could be extracted."
            )

        update_job(
            job_id,
            stage="Generating assessment bank",
            message="Creating and validating comprehension questions.",
        )

        repository_graph = RepositoryGraph(graph_data)
        candidates = generate_candidates(repository_graph)

        accepted, rejected = evaluate_candidates(
            candidates,
            repository_graph,
        )

        deduplicated, duplicate_rejections = deduplicate_candidates(accepted)

        selected_questions = select_diverse_questions(
            deduplicated,
            limit=10,
        )

        update_job(
            job_id,
            stage="Saving analysis",
            message="Saving the graph, question bank and repository report.",
        )

        analysis_directory = repository_path / ".repoatlas"
        analysis_directory.mkdir(parents=True, exist_ok=True)

        graph_path = analysis_directory / "graph.json"
        questions_path = analysis_directory / "questions.json"
        report_path = analysis_directory / "analysis_report.json"
        history_path = analysis_directory / "correction_history.json"
        assessment_path = analysis_directory / "assessment_report.json"

        save_json(graph_data, graph_path)
        save_json(selected_questions, questions_path)
        save_json([], history_path)

        report = {
            "repository": metadata,
            "total_candidates": len(candidates),
            "accepted_candidates": len(accepted),
            "rejected_candidates": len(rejected),
            "duplicate_rejections": len(duplicate_rejections),
            "selected_questions": len(selected_questions),
            "graph_nodes": len(graph_data["nodes"]),
            "graph_edges": len(graph_data["edges"]),
            "diagnostics": graph_data["repo_metadata"].get("diagnostics", []),
        }
        save_json(report, report_path)

        new_engine = GraphCorrectionEngine(graph_data)

        # Switch active state only after the entire analysis succeeds.
        with state_lock:
            engine = new_engine
            question_bank = selected_questions
            active_repository = metadata
            active_graph_path = graph_path
            active_questions_path = questions_path
            active_history_path = history_path
            active_report_path = assessment_path

        update_job(
            job_id,
            status="completed",
            stage="Complete",
            message="Repository analysis completed successfully.",
            result={
                "repository": metadata,
                "language_counts": detection["language_counts"],
                "graph": {
                    "nodes": len(graph_data["nodes"]),
                    "edges": len(graph_data["edges"]),
                },
                "questions": {
                    "candidates": len(candidates),
                    "accepted": len(accepted),
                    "rejected": len(rejected),
                    "selected": len(selected_questions),
                },
                "diagnostics": len(
                    graph_data["repo_metadata"].get("diagnostics", [])
                ),
            },
        )

    except InvalidRepositoryURLError as error:
        update_job(
            job_id,
            status="failed",
            stage="Failed",
            message=str(error),
        )

    except RepositoryManagerError as error:
        update_job(
            job_id,
            status="failed",
            stage="Failed",
            message=str(error),
        )

    except (ValueError, OSError) as error:
        update_job(
            job_id,
            status="failed",
            stage="Failed",
            message=str(error),
        )

    except Exception as error:
        update_job(
            job_id,
            status="failed",
            stage="Failed",
            message=f"Repository analysis failed: {error}",
        )


def convert_questions_for_evaluator(questions):
    converted = []

    for question in questions:
        edge_pairs = []

        for edge in question.get("expected_edges", []):
            if isinstance(edge, (list, tuple)) and len(edge) == 2:
                edge_pairs.append(tuple(edge))
                continue

            if isinstance(edge, str) and " -> " in edge:
                source, target = edge.split(" -> ", 1)
                edge_pairs.append((source, target))

        converted.append({
            **question,
            "expected_edges": edge_pairs,
            "expected_direction": question.get(
                "direction",
                question.get("expected_direction", "none"),
            ),
        })

    return converted


@app.get("/")
def dashboard():
    index = WEB_DIR / "index.html"

    if not index.exists():
        raise HTTPException(404, "Dashboard not found.")

    return FileResponse(index)


@app.get("/api/health")
def health():
    return {"status": "healthy", "application": "RepoAtlas"}


@app.post("/api/repositories/analyze", status_code=202)
def start_repository_analysis(request: RepositoryAnalysisRequest):
    with job_lock:
        if any(
            job["status"] == "running"
            for job in jobs.values()
        ):
            raise HTTPException(
                409,
                "Another repository analysis is already running.",
            )

        job_id = uuid.uuid4().hex
        create_job(job_id)

    try:
        executor.submit(
            run_repository_analysis,
            job_id,
            request.github_url,
        )
    except RuntimeError as error:
        update_job(
            job_id,
            status="failed",
            stage="Failed",
            message=f"Could not start analysis: {error}",
        )
        raise HTTPException(503, "The analysis worker is unavailable.")

    return {"job_id": job_id, "status": "running"}


@app.get("/api/repositories/jobs/{job_id}")
def get_analysis_job(job_id: str):
    job = get_job_copy(job_id)

    if job is None:
        raise HTTPException(404, "Analysis job not found.")

    return job


@app.get("/api/repositories/active")
def get_active_repository():
    with state_lock:
        return {
            "repository": copy.deepcopy(active_repository),
            "loaded": active_repository is not None,
        }


@app.get("/api/graph")
def get_graph():
    graph = current_graph()

    return {
        **graph,
        "summary": {
            "total_nodes": len(graph["nodes"]),
            "total_edges": len(graph["edges"]),
        },
    }


@app.get("/api/nodes/{node_id}")
def get_node(node_id: str):
    graph = current_graph()
    node = get_node_index(graph).get(node_id)

    if node is None:
        raise HTTPException(404, "Node not found.")

    connected_edges = [
        edge for edge in graph["edges"]
        if edge["source"] == node_id or edge["target"] == node_id
    ]

    return {"node": node, "relationships": connected_edges}


@app.get("/api/edges/{edge_id}")
def get_edge(edge_id: str):
    graph = current_graph()

    edge = next(
        (item for item in graph["edges"] if item["id"] == edge_id),
        None,
    )

    if edge is None:
        raise HTTPException(404, "Relationship not found.")

    nodes = get_node_index(graph)

    return {
        "edge": edge,
        "source_node": nodes[edge["source"]],
        "target_node": nodes[edge["target"]],
    }


@app.get("/api/questions")
def get_questions():
    questions = current_questions()

    return {
        "total": len(questions),
        "questions": questions,
    }


@app.post("/api/assessment/submit")
def submit_assessment(request: AssessmentSubmission):
    questions = current_questions()

    if not questions:
        raise HTTPException(
            400,
            "There are no assessment questions available.",
        )

    answers = [
        {"id": item.id, "answer": item.answer}
        for item in request.answers
    ]

    try:
        evaluator_questions = convert_questions_for_evaluator(questions)

        report = evaluate(
            current_graph(),
            evaluator_questions,
            answers,
        )

        save_json(report, active_report_path)

        return {"status": "scored", "report": report}

    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(400, str(error))


@app.get("/api/corrections/history")
def correction_history():
    with state_lock:
        history = engine.get_history()

    return {
        "total": len(history),
        "history": history,
    }


@app.post("/api/corrections")
def apply_correction(request: CorrectionRequest):
    try:
        correction = request.model_dump(exclude_none=True)

        with state_lock:
            affected = engine.find_affected_questions(
                question_bank,
                correction,
            )
            record = engine.apply_correction(correction)
            graph = engine.get_corrected_graph()

        return {
            "status": "success",
            "correction": record,
            "affected_questions": affected,
            "graph_summary": {
                "nodes": len(graph["nodes"]),
                "edges": len(graph["edges"]),
            },
        }

    except ValueError as error:
        raise HTTPException(400, str(error))


@app.post("/api/corrections/undo")
def undo_correction():
    try:
        with state_lock:
            record = engine.undo_last()
            graph = engine.get_corrected_graph()

        return {
            "status": "success",
            "undone": record,
            "graph_summary": {
                "nodes": len(graph["nodes"]),
                "edges": len(graph["edges"]),
            },
        }

    except ValueError as error:
        raise HTTPException(400, str(error))


@app.post("/api/questions/regenerate")
def regenerate_questions(request: RegenerationRequest):
    global question_bank

    if not request.question_ids:
        raise HTTPException(
            400,
            "Provide at least one affected question ID.",
        )

    try:
        with state_lock:
            known_ids = {question["id"] for question in question_bank}
            unknown_ids = set(request.question_ids) - known_ids

            if unknown_ids:
                raise HTTPException(
                    400,
                    f"Unknown question IDs: {sorted(unknown_ids)}",
                )

            result = regenerate_affected_questions(
                engine.get_corrected_graph(),
                question_bank,
                request.question_ids,
            )

            question_bank = result["questions"]

        return {
            "status": "success",
            "total_questions": len(question_bank),
            "regenerated": result["regenerated"],
            "removed": result["removed"],
            "rejected_candidates": result["rejected_candidates"],
            "rejected_duplicates": result["rejected_duplicates"],
            "rejected_evidence": result["rejected_evidence"],
        }

    except HTTPException:
        raise

    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(400, str(error))


@app.post("/api/save")
def save_corrected_state():
    try:
        with state_lock:
            engine.save(active_graph_path, active_history_path)
            save_json(question_bank, active_questions_path)

        return {
            "status": "saved",
            "files": {
                "graph": str(active_graph_path),
                "history": str(active_history_path),
                "questions": str(active_questions_path),
            },
        }

    except OSError as error:
        raise HTTPException(500, str(error))
