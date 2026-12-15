
import copy
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from extractor.correction_engine import GraphCorrectionEngine
from extractor.regeneration_engine import regenerate_affected_questions


# --------------------------------------------------
# PATHS
# --------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent

GRAPH_PATH = ROOT / "output" / "graph.json"
QUESTIONS_PATH = ROOT / "questions" / "final_question_bank.json"

CORRECTED_GRAPH_PATH = ROOT / "output" / "corrected_graph.json"
HISTORY_PATH = ROOT / "output" / "correction_history.json"
CORRECTED_QUESTIONS_PATH = ROOT / "questions" / "corrected_question_bank.json"

WEB_DIR = ROOT / "web"
STATIC_DIR = WEB_DIR / "static"


# --------------------------------------------------
# APPLICATION
# --------------------------------------------------

app = FastAPI(
    title="RepoAtlas",
    description="Repository comprehension and graph correction system",
    version="1.1.0",
)

app.mount(
    "/static",
    StaticFiles(directory=str(STATIC_DIR)),
    name="static",
)


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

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


# --------------------------------------------------
# APPLICATION STATE
# --------------------------------------------------

engine = None
question_bank = None


def initialize_state():
    global engine, question_bank

    engine = GraphCorrectionEngine.from_file(GRAPH_PATH)

    with QUESTIONS_PATH.open(
        "r",
        encoding="utf-8-sig",
    ) as file:
        question_bank = json.load(file)


initialize_state()


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def current_graph():
    return engine.get_corrected_graph()


def current_questions():
    return copy.deepcopy(question_bank)


def get_node_index(graph):
    return {
        node["id"]: node
        for node in graph["nodes"]
    }


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.get("/")
def dashboard():
    index = WEB_DIR / "index.html"

    if not index.exists():
        raise HTTPException(
            status_code=404,
            detail="Dashboard not found.",
        )

    return FileResponse(index)


@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "application": "RepoAtlas",
    }


# --------------------------------------------------
# GRAPH API
# --------------------------------------------------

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
        if edge["source"] == node_id
        or edge["target"] == node_id
    ]

    return {
        "node": node,
        "relationships": connected_edges,
    }


@app.get("/api/edges/{edge_id}")
def get_edge(edge_id: str):
    graph = current_graph()

    edge = next(
        (
            item for item in graph["edges"]
            if item["id"] == edge_id
        ),
        None,
    )

    if edge is None:
        raise HTTPException(404, "Edge not found.")

    nodes = get_node_index(graph)

    return {
        "edge": edge,
        "source_node": nodes[edge["source"]],
        "target_node": nodes[edge["target"]],
    }


# --------------------------------------------------
# QUESTION API
# --------------------------------------------------

@app.get("/api/questions")
def get_questions():
    return {
        "total": len(question_bank),
        "questions": current_questions(),
    }


# --------------------------------------------------
# CORRECTIONS
# --------------------------------------------------

@app.post("/api/corrections")
def apply_correction(request: CorrectionRequest):
    try:
        correction = request.model_dump(exclude_none=True)

        affected = engine.find_affected_questions(
            question_bank,
            correction,
        )

        record = engine.apply_correction(correction)

        return {
            "status": "success",
            "correction": record,
            "affected_questions": affected,
            "graph_summary": {
                "nodes": len(current_graph()["nodes"]),
                "edges": len(current_graph()["edges"]),
            },
        }

    except ValueError as error:
        raise HTTPException(400, str(error))


@app.post("/api/corrections/undo")
def undo_correction():
    try:
        record = engine.undo_last()

        return {
            "status": "success",
            "undone": record,
            "graph_summary": {
                "nodes": len(current_graph()["nodes"]),
                "edges": len(current_graph()["edges"]),
            },
        }

    except ValueError as error:
        raise HTTPException(400, str(error))


@app.get("/api/corrections/history")
def correction_history():
    return {
        "total": len(engine.get_history()),
        "history": engine.get_history(),
    }


# --------------------------------------------------
# QUESTION REGENERATION
# --------------------------------------------------

@app.post("/api/questions/regenerate")
def regenerate_questions(request: RegenerationRequest):
    global question_bank

    if not request.question_ids:
        raise HTTPException(
            400,
            "Provide at least one affected question ID.",
        )

    known_ids = {
        question["id"]
        for question in question_bank
    }

    unknown_ids = set(request.question_ids) - known_ids

    if unknown_ids:
        raise HTTPException(
            400,
            f"Unknown question IDs: {sorted(unknown_ids)}",
        )

    try:
        result = regenerate_affected_questions(
            current_graph(),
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

    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(400, str(error))


# --------------------------------------------------
# SAVE CORRECTED STATE
# --------------------------------------------------

@app.post("/api/save")
def save_corrected_state():
    try:
        engine.save(
            CORRECTED_GRAPH_PATH,
            HISTORY_PATH,
        )

        with CORRECTED_QUESTIONS_PATH.open(
            "w",
            encoding="utf-8",
        ) as file:
            json.dump(
                question_bank,
                file,
                indent=2,
                ensure_ascii=False,
            )
            file.write("\n")

        return {
            "status": "saved",
            "files": {
                "graph": str(CORRECTED_GRAPH_PATH),
                "history": str(HISTORY_PATH),
                "questions": str(CORRECTED_QUESTIONS_PATH),
            },
        }

    except OSError as error:
        raise HTTPException(500, str(error))
