
"use strict";

const API = {
    health: "/api/health",
    analyze: "/api/repositories/analyze",
    job: id => `/api/repositories/jobs/${encodeURIComponent(id)}`,
    active: "/api/repositories/active",
    graph: "/api/graph",
    node: id => `/api/nodes/${encodeURIComponent(id)}`,
    questions: "/api/questions",
    mcqQuestions: "/api/mcq/questions",
    mcqSubmit: "/api/mcq/submit",
    history: "/api/corrections/history",
    corrections: "/api/corrections",
    undo: "/api/corrections/undo",
    save: "/api/save"
};

const $ = id => document.getElementById(id);
const svgNS = "http://www.w3.org/2000/svg";

let graphData = null;
let activeRepository = null;
let fileGroups = new Map();
let selectedFile = null;
let selectedNode = null;

let assessmentQuestions = [];
let assessmentAnswers = {};
let assessmentIndex = 0;
let latestAssessment = null;
let assessmentSubmitting = false;

let zoom = 1;
let panX = 0;
let panY = 0;
let dragging = false;
let dragPoint = null;
let analysisRunning = false;

const languageColors = {
    python: "#4d91c7",
    javascript: "#d9b54c",
    typescript: "#4387cb",
    java: "#d98253",
    c: "#718da8",
    cpp: "#8d80bd",
    go: "#4cabb0",
    rust: "#b47c5a"
};

/* =========================================
   GENERAL HELPERS
========================================= */

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}

async function api(url, options = {}) {
    const response = await fetch(new URL(url, "https://repoatlas-production-59e93e9c.up.railway.app"), {
        ...options,
        headers: {
            ...(options.body ? {
                "Content-Type": "application/json"
            } : {}),
            ...options.headers
        }
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(
            data.detail || data.message ||
            `Request failed (${response.status})`
        );
    }

    return data;
}

function showToast(message) {
    const toast = $("toast");

    toast.textContent = message;
    toast.classList.add("visible");

    clearTimeout(showToast.timer);

    showToast.timer = setTimeout(() => {
        toast.classList.remove("visible");
    }, 2800);
}

function setConnection(online) {
    $("connectionDot").className =
        `status-dot ${online ? "online" : "offline"}`;

    $("connectionLabel").textContent =
        online ? "Backend connected" : "Backend unavailable";
}

function setText(id, value) {
    $(id).textContent = value ?? "";
}

function getNodeKind(node) {
    return String(node.kind || "symbol").toLowerCase();
}

function getNodeName(node) {
    return node.name || "Unnamed element";
}

function formatNumber(value) {
    return Number(value || 0).toLocaleString("en-IN");
}

/* =========================================
   PAGE NAVIGATION
========================================= */

function showPage(pageName) {
    const page = $(`page-${pageName}`);

    if (!page) return;

    document.querySelectorAll(".page").forEach(element => {
        element.classList.remove("active");
    });

    page.classList.add("active");

    document.querySelectorAll(".nav-item").forEach(button => {
        button.classList.toggle(
            "active",
            button.dataset.page === pageName
        );
    });

    const labels = {
        dashboard: "Dashboard",
        explorer: "Code Explorer",
        dependencies: "Dependencies",
        assessment: "MCQ Assessment",
        corrections: "Corrections",
        reports: "Reports"
    };

    setText("pageBreadcrumb", labels[pageName] || pageName);

    if (pageName === "dependencies") {
        renderDependencyGraph();
    }

    if (pageName === "corrections") {
        loadCorrectionData();
    }

    if (pageName === "reports") {
        renderReport();
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
}

document.querySelectorAll("[data-page]").forEach(button => {
    button.addEventListener("click", () => {
        showPage(button.dataset.page);
    });
});

document.querySelectorAll("[data-page-link]").forEach(button => {
    button.addEventListener("click", () => {
        showPage(button.dataset.pageLink);
    });
});

/* =========================================
   BACKEND CONNECTION
========================================= */

async function checkBackend() {
    try {
        await api(API.health);
        setConnection(true);
        return true;
    } catch {
        setConnection(false);
        return false;
    }
}

/* =========================================
   REPOSITORY ANALYSIS
========================================= */

function updateAnalysisProgress(stage, message) {
    const stages = [
        "Preparing analysis",
        "Cloning repository",
        "Detecting languages",
        "Building dependency graph",
        "Generating assessment bank",
        "Saving analysis",
        "Complete"
    ];

    let index = stages.indexOf(stage);

    if (index < 0) index = 0;

    $("analysisProgress").classList.remove("hidden");
    $("analysisError").classList.add("hidden");

    setText("progressStage", stage || "Analyzing repository...");
    setText("progressMessage", message || "Please wait...");

    const percentage = Math.round(
        ((index + 1) / stages.length) * 100
    );

    $("progressPercent").textContent = `${percentage}%`;
    $("progressBar").style.width = `${percentage}%`;
}

function showAnalysisError(message) {
    $("analysisError").textContent = message;
    $("analysisError").classList.remove("hidden");
    $("analysisProgress").classList.add("hidden");
}

async function beginRepositoryAnalysis(event) {
    event.preventDefault();

    if (analysisRunning) return;

    const githubUrl = $("repositoryUrl").value.trim();

    if (!githubUrl) {
        showToast("Enter a GitHub repository URL.");
        return;
    }

    analysisRunning = true;
    $("analyzeButton").disabled = true;
    $("analysisError").classList.add("hidden");

    updateAnalysisProgress(
        "Preparing analysis",
        "Connecting to the RepoAtlas backend..."
    );

    try {
        if (!await checkBackend()) {
            throw new Error(
                "Backend unavailable. Start the FastAPI server and try again."
            );
        }

        const result = await api(API.analyze, {
            method: "POST",
            body: JSON.stringify({
                github_url: githubUrl
            })
        });

        if (!result.job_id) {
            throw new Error("The server did not return an analysis job ID.");
        }

        await pollAnalysis(result.job_id);
        await loadDashboardData();

        $("analysisProgress").classList.add("hidden");

        showToast("Repository analysis completed.");
        showPage("dashboard");

    } catch (error) {
        showAnalysisError(error.message);

    } finally {
        analysisRunning = false;
        $("analyzeButton").disabled = false;
    }
}

async function pollAnalysis(jobId) {
    for (let attempt = 0; attempt < 180; attempt++) {
        const job = await api(API.job(jobId));

        updateAnalysisProgress(job.stage, job.message);

        if (job.status === "completed") {
            return;
        }

        if (job.status === "failed") {
            throw new Error(job.message || "Repository analysis failed.");
        }

        await new Promise(resolve => setTimeout(resolve, 1000));
    }

    throw new Error(
        "Analysis timed out. Check the backend terminal for details."
    );
}

$("analyzeForm").addEventListener("submit", beginRepositoryAnalysis);

/* =========================================
   LOAD REPOSITORY DATA
========================================= */

async function loadDashboardData() {
    const [active, graph] = await Promise.all([
        api(API.active),
        api(API.graph)
    ]);

    if (!active.loaded || !active.repository) {
        throw new Error("No analyzed repository is currently loaded.");
    }

    activeRepository = active.repository;
    graphData = graph;

    selectedFile = null;
    selectedNode = null;

    // A new repository means the old assessment is no longer valid.
    assessmentQuestions = [];
    assessmentAnswers = {};
    assessmentIndex = 0;
    latestAssessment = null;
    assessmentSubmitting = false;

    resetAssessmentInterface();

    renderDashboard();
    prepareExplorer();
    populateCorrectionSelectors();
    renderReport();
}

async function refreshDashboard() {
    try {
        const online = await checkBackend();

        if (!online) {
            showToast("Cannot connect to the backend.");
            return;
        }

        await loadDashboardData();
        showToast("Repository information refreshed.");

    } catch (error) {
        showToast(error.message);
    }
}

$("refreshButton").addEventListener("click", refreshDashboard);

/* =========================================
   DASHBOARD
========================================= */

function renderDashboard() {
    const nodes = graphData?.nodes || [];
    const edges = graphData?.edges || [];

    const repositoryName =
        activeRepository.repository ||
        activeRepository.name ||
        activeRepository.full_name ||
        "Repository";

    const fullName =
        activeRepository.full_name || repositoryName;

    const filePaths = new Set(
        nodes.map(node => node.file_path).filter(Boolean)
    );

    const languages = getLanguageCounts();

    $("repositoryAvatar").textContent =
        repositoryName.charAt(0).toUpperCase();

    setText("repositoryName", fullName);

    setText(
        "repositoryDescription",
        `Analyzed repository · ${activeRepository.commit_sha || "Commit information unavailable"}`
    );

    setText("topRepository", fullName);
    setText("statNodes", formatNumber(nodes.length));
    setText("statEdges", formatNumber(edges.length));

    setText(
        "statFiles",
        formatNumber(activeRepository.supported_file_count ?? filePaths.size)
    );

    setText("statLanguages", Object.keys(languages).length);

    $("repositoryStatus").textContent = "Analysis complete";
    $("repositoryStatus").classList.add("success");

    renderLanguageSummary(languages);

    setText(
        "graphSummary",
        `${nodes.length} code elements · ${edges.length} relationships`
    );

    $("assessmentNotice").textContent =
        "Questions are generated from the analyzed repository dependency graph.";

    renderReport();
}

function getLanguageCounts() {
    const supplied =
        activeRepository?.language_counts ||
        graphData?.repo_metadata?.language_counts;

    if (supplied && Object.keys(supplied).length) {
        return supplied;
    }

    const counts = {};

    (graphData?.nodes || []).forEach(node => {
        const language = String(node.language || "unknown").toLowerCase();
        counts[language] = (counts[language] || 0) + 1;
    });

    return counts;
}

function renderLanguageSummary(counts) {
    const container = $("languageSummary");
    container.replaceChildren();

    const entries = Object.entries(counts)
        .sort((a, b) => b[1] - a[1]);

    const total = entries.reduce(
        (sum, [, count]) => sum + Number(count),
        0
    );

    if (!entries.length || total <= 0) {
        container.textContent = "No language information available.";
        container.classList.add("empty-state");
        return;
    }

    container.classList.remove("empty-state");

    entries.forEach(([language, count]) => {
        const row = document.createElement("div");
        row.className = "language-item";

        const name = document.createElement("span");
        name.className = "language-name";
        name.textContent = language;

        const track = document.createElement("div");
        track.className = "language-track";

        const fill = document.createElement("div");
        fill.className = "language-fill";
        fill.style.width = `${(count / total) * 100}%`;
        fill.style.background =
            languageColors[language] || "var(--green)";

        track.appendChild(fill);

        const value = document.createElement("span");
        value.className = "language-value";
        value.textContent = String(count);

        row.append(name, track, value);
        container.appendChild(row);
    });
}

/* =========================================
   CODE EXPLORER
========================================= */

function prepareExplorer() {
    fileGroups.clear();

    (graphData?.nodes || []).forEach(node => {
        const path = node.file_path || "Unknown file";

        if (!fileGroups.has(path)) {
            fileGroups.set(path, []);
        }

        fileGroups.get(path).push(node);
    });

    setText("fileCountLabel", `${fileGroups.size} files`);

    renderFileList();
}

function renderFileList(filter = "") {
    const container = $("fileList");
    container.replaceChildren();

    const paths = [...fileGroups.keys()]
        .filter(path => path.toLowerCase().includes(filter.toLowerCase()))
        .sort();

    if (!paths.length) {
        container.textContent = filter
            ? "No matching files found."
            : "No source files found.";

        container.classList.add("empty-state");
        return;
    }

    container.classList.remove("empty-state");

    paths.forEach(path => {
        const nodes = fileGroups.get(path);
        const row = document.createElement("button");

        row.className = "file-entry";
        row.classList.toggle("selected", selectedFile === path);

        const icon = document.createElement("span");
        icon.textContent = "▤";

        const name = document.createElement("span");
        name.textContent = path.split(/[\\/]/).pop();
        name.title = path;

        const count = document.createElement("small");
        count.textContent = `${nodes.length} elements`;

        row.append(icon, name, count);

        row.addEventListener("click", () => {
            selectedFile = path;
            renderFileList($("fileSearch").value);
            renderSymbols(path);
        });

        container.appendChild(row);
    });
}

function renderSymbols(path) {
    const nodes = fileGroups.get(path) || [];

    setText(
        "selectedFileTitle",
        path.split(/[\\/]/).pop()
    );

    setText("selectedFilePath", path);

    const container = $("symbolList");
    container.replaceChildren();

    if (!nodes.length) {
        container.textContent = "No code elements found in this file.";
        return;
    }

    nodes
        .slice()
        .sort((a, b) => (a.start_line || 0) - (b.start_line || 0))
        .forEach(node => {
            const row = document.createElement("button");
            row.className = "symbol-entry";

            const icon = document.createElement("span");
            icon.className = "symbol-kind";
            icon.textContent = getNodeKind(node).charAt(0).toUpperCase();

            const name = document.createElement("span");
            name.textContent = getNodeName(node);

            const location = document.createElement("small");
            location.textContent = `Line ${node.start_line || "?"}`;

            row.append(icon, name, location);

            row.addEventListener("click", () => {
                selectGraphNode(node.id);
                showPage("dependencies");
            });

            container.appendChild(row);
        });
}

$("fileSearch").addEventListener("input", event => {
    renderFileList(event.target.value);
});

/* =========================================
   LIGHTWEIGHT DEPENDENCY GRAPH
========================================= */

function svgElement(tag, attributes = {}) {
    const element = document.createElementNS(svgNS, tag);

    Object.entries(attributes).forEach(([key, value]) => {
        element.setAttribute(key, String(value));
    });

    return element;
}

function renderDependencyGraph() {
    const viewport = $("dependencyViewport");
    viewport.replaceChildren();

    const allNodes = graphData?.nodes || [];
    const allEdges = graphData?.edges || [];

    $("graphEmpty").classList.toggle("hidden", allNodes.length > 0);

    if (!allNodes.length) return;

    const MAX_NODES = 100;
    const MAX_EDGES = 160;

    const degree = new Map();

    allNodes.forEach(node => {
        degree.set(node.id, 0);
    });

    allEdges.forEach(edge => {
        degree.set(
            edge.source,
            (degree.get(edge.source) || 0) + 1
        );

        degree.set(
            edge.target,
            (degree.get(edge.target) || 0) + 1
        );
    });

    const visibleNodes = [...allNodes]
        .sort((a, b) => degree.get(b.id) - degree.get(a.id))
        .slice(0, MAX_NODES);

    const visibleIds = new Set(
        visibleNodes.map(node => node.id)
    );

    const visibleEdges = allEdges
        .filter(edge =>
            visibleIds.has(edge.source) &&
            visibleIds.has(edge.target)
        )
        .slice(0, MAX_EDGES);

    const width = 1200;
    const height = 700;
    const columns = 10;

    const cellWidth = width / columns;
    const rows = Math.ceil(visibleNodes.length / columns);
    const cellHeight = height / Math.max(rows, 1);

    const positions = new Map();

    visibleNodes.forEach((node, index) => {
        const column = index % columns;
        const row = Math.floor(index / columns);

        positions.set(node.id, {
            x: column * cellWidth + cellWidth / 2,
            y: row * cellHeight + cellHeight / 2
        });
    });

    const edgeGroup = svgElement("g");
    const nodeGroup = svgElement("g");

    visibleEdges.forEach(edge => {
        const from = positions.get(edge.source);
        const to = positions.get(edge.target);

        if (!from || !to) return;

        edgeGroup.appendChild(svgElement("line", {
            x1: from.x,
            y1: from.y,
            x2: to.x,
            y2: to.y,
            class: "graph-edge"
        }));
    });

    visibleNodes.forEach(node => {
        const point = positions.get(node.id);
        const kind = getNodeKind(node);

        const group = svgElement("g", {
            class: `graph-node ${kind}`,
            transform: `translate(${point.x} ${point.y})`,
            "data-id": node.id,
            tabindex: "0",
            role: "button"
        });

        const radius =
            kind === "module" ? 10 :
            kind === "class" ? 8 : 6;

        group.appendChild(
            svgElement("circle", { r: radius })
        );

        const label = svgElement("text", { y: -15 });
        const name = getNodeName(node);

        label.textContent =
            name.length > 17
                ? `${name.slice(0, 15)}…`
                : name;

        group.appendChild(label);

        group.addEventListener("click", () => {
            selectGraphNode(node.id);
        });

        group.addEventListener("keydown", event => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                selectGraphNode(node.id);
            }
        });

        nodeGroup.appendChild(group);
    });

    viewport.append(edgeGroup, nodeGroup);

    setText(
        "graphSummary",
        `${visibleNodes.length} of ${allNodes.length} nodes · ${visibleEdges.length} of ${allEdges.length} relationships displayed`
    );

    resetGraph();

    if (selectedNode) {
        document.querySelectorAll(".graph-node").forEach(element => {
            element.classList.toggle(
                "selected",
                element.dataset.id === selectedNode
            );
        });
    }
}

function updateGraphTransform() {
    $("dependencyViewport").setAttribute(
        "transform",
        `translate(${panX} ${panY}) scale(${zoom})`
    );
}

function resetGraph() {
    zoom = 1;
    panX = 0;
    panY = 0;
    updateGraphTransform();
}

$("graphZoomIn").addEventListener("click", () => {
    zoom = Math.min(2.5, zoom * 1.2);
    updateGraphTransform();
});

$("graphZoomOut").addEventListener("click", () => {
    zoom = Math.max(0.4, zoom / 1.2);
    updateGraphTransform();
});

$("graphReset").addEventListener("click", resetGraph);

const dependencySvg = $("dependencySvg");

dependencySvg.addEventListener("pointerdown", event => {
    if (event.target.closest(".graph-node")) return;

    dragging = true;
    dragPoint = {
        x: event.clientX,
        y: event.clientY
    };

    dependencySvg.classList.add("dragging");
    dependencySvg.setPointerCapture(event.pointerId);
});

dependencySvg.addEventListener("pointermove", event => {
    if (!dragging || !dragPoint) return;

    const rect = dependencySvg.getBoundingClientRect();

    panX += (event.clientX - dragPoint.x) * (1200 / rect.width);
    panY += (event.clientY - dragPoint.y) * (700 / rect.height);

    dragPoint = {
        x: event.clientX,
        y: event.clientY
    };

    updateGraphTransform();
});

function stopGraphDragging() {
    dragging = false;
    dragPoint = null;
    dependencySvg.classList.remove("dragging");
}

dependencySvg.addEventListener("pointerup", stopGraphDragging);
dependencySvg.addEventListener("pointercancel", stopGraphDragging);
dependencySvg.addEventListener("lostpointercapture", stopGraphDragging);

dependencySvg.addEventListener("wheel", event => {
    event.preventDefault();

    zoom = Math.max(
        0.4,
        Math.min(2.5, zoom * (event.deltaY < 0 ? 1.1 : 0.9))
    );

    updateGraphTransform();
}, { passive: false });

async function selectGraphNode(nodeId) {
    selectedNode = nodeId;

    document.querySelectorAll(".graph-node").forEach(element => {
        element.classList.toggle(
            "selected",
            element.dataset.id === nodeId
        );
    });

    const inspector = $("nodeInspector");
    inspector.textContent = "Loading node details...";

    try {
        const data = await api(API.node(nodeId));
        const node = data.node;
        const relationships = data.relationships || [];

        inspector.replaceChildren();

        const title = document.createElement("strong");
        title.textContent = getNodeName(node);

        const info = document.createElement("p");
        info.textContent =
            `${node.kind} · ${node.language} · ${node.file_path} · Lines ${node.start_line}-${node.end_line}`;

        const relation = document.createElement("p");
        relation.textContent =
            `${relationships.length} connected relationships`;

        inspector.append(title, info, relation);

    } catch (error) {
        inspector.textContent = error.message;
    }
}

/* =========================================
   MCQ ASSESSMENT
   Questions and scoring come from the backend.
========================================= */

async function startAssessment() {
    if (!graphData || !activeRepository) {
        showToast("Analyze a repository before starting the assessment.");
        return;
    }

    const startButton = $("startAssessment");
    startButton.disabled = true;
    startButton.textContent = "Loading questions...";

    try {
        const data = await api(API.mcqQuestions);

        if (!Array.isArray(data.questions) || !data.questions.length) {
            throw new Error(
                "The backend did not generate any MCQ questions for this repository."
            );
        }

        assessmentQuestions = data.questions;
        assessmentAnswers = {};
        assessmentIndex = 0;
        latestAssessment = null;
        assessmentSubmitting = false;

        validateAssessmentQuestions();

        $("assessmentIntro").classList.add("hidden");
        $("assessmentResult").classList.add("hidden");
        $("assessmentQuiz").classList.remove("hidden");

        setText(
            "assessmentNotice",
            `${data.total ?? assessmentQuestions.length} repository-based questions are available.`
        );

        renderAssessmentQuestion();

    } catch (error) {
        showToast(error.message);

    } finally {
        startButton.disabled = false;
        startButton.textContent = "Start assessment →";
    }
}

function validateAssessmentQuestions() {
    assessmentQuestions.forEach((question, index) => {
        if (!question.id || !question.question) {
            throw new Error(
                `Question ${index + 1} has an invalid response from the backend.`
            );
        }

        if (!Array.isArray(question.options) || question.options.length !== 4) {
            throw new Error(
                `Question ${index + 1} does not contain exactly four options.`
            );
        }

        question.options.forEach(option => {
            if (!option.id || option.text === undefined) {
                throw new Error(
                    `Question ${index + 1} contains an invalid option.`
                );
            }
        });
    });
}

function renderAssessmentQuestion() {
    const question = assessmentQuestions[assessmentIndex];

    if (!question) return;

    const total = assessmentQuestions.length;
    const answered = Object.keys(assessmentAnswers).length;

    setText(
        "questionCounter",
        `Question ${assessmentIndex + 1} of ${total}`
    );

    setText("answeredCounter", `${answered} answered`);

    setText(
        "questionTag",
        question.relationship
            ? `${String(question.relationship).toUpperCase()} RELATIONSHIP`
            : "REPOSITORY QUESTION"
    );

    setText("questionText", question.question);

    $("quizProgressBar").style.width =
        `${((assessmentIndex + 1) / total) * 100}%`;

    const optionsContainer = $("answerOptions");
    optionsContainer.replaceChildren();

    question.options.forEach((option, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "answer-option";

        const selected =
            assessmentAnswers[question.id] === option.id;

        button.classList.toggle("selected", selected);

        const letter = document.createElement("span");
        letter.className = "option-letter";
        letter.textContent = String.fromCharCode(65 + index);

        const label = document.createElement("span");
        label.textContent = option.text;

        button.append(letter, label);

        button.addEventListener("click", () => {
            if (assessmentSubmitting) return;

            assessmentAnswers[question.id] = option.id;
            renderAssessmentQuestion();
        });

        optionsContainer.appendChild(button);
    });

    $("previousQuestion").disabled = assessmentIndex === 0;

    const last = assessmentIndex === total - 1;

    $("nextQuestion").classList.toggle("hidden", last);
    $("submitAssessment").classList.toggle("hidden", !last);

    setText(
        "submitAssessment",
        assessmentSubmitting ? "Submitting..." : "Submit assessment"
    );
}

function moveQuestion(direction) {
    const next = assessmentIndex + direction;

    if (next < 0 || next >= assessmentQuestions.length) return;

    assessmentIndex = next;
    renderAssessmentQuestion();
}

async function submitAssessment() {
    if (assessmentSubmitting) return;

    if (!assessmentQuestions.length) {
        showToast("Start an assessment first.");
        return;
    }

    assessmentSubmitting = true;

    $("submitAssessment").disabled = true;
    $("previousQuestion").disabled = true;

    try {
        const answers = assessmentQuestions
            .filter(question => assessmentAnswers[question.id])
            .map(question => ({
                id: question.id,
                option_id: assessmentAnswers[question.id]
            }));

        const response = await api(API.mcqSubmit, {
            method: "POST",
            body: JSON.stringify({ answers })
        });

        if (response.status !== "scored" || !response.report) {
            throw new Error("The backend did not return a scored assessment report.");
        }

        latestAssessment = response.report;

        renderAssessmentResult(latestAssessment);

        $("assessmentQuiz").classList.add("hidden");
        $("assessmentResult").classList.remove("hidden");

        renderReport();

        showToast("Assessment submitted and scored successfully.");

    } catch (error) {
        showToast(error.message);

        assessmentSubmitting = false;
        $("submitAssessment").disabled = false;
        $("previousQuestion").disabled = assessmentIndex === 0;
        renderAssessmentQuestion();
    }
}

function renderAssessmentResult(report) {
    const correct = Number(report.correct || 0);
    const incorrect = Number(report.incorrect || 0);
    const unanswered = Number(report.unanswered || 0);
    const total = Number(report.total || assessmentQuestions.length);
    const percentage = Number(report.percentage || 0);

    setText(
        "resultHeading",
        percentage >= 80
            ? "Excellent work!"
            : percentage >= 50
                ? "Good effort!"
                : "Keep practising!"
    );

    setText("resultScore", `${report.score ?? correct}/${total}`);
    setText("resultCorrect", correct);
    setText("resultWrong", incorrect + unanswered);
    setText("resultPercent", `${percentage}%`);

    let message;

    if (percentage >= 80) {
        message = "You have a good understanding of the repository relationships covered in this assessment.";
    } else if (percentage >= 50) {
        message = "You are making progress. Review the explanations and graph evidence below.";
    } else {
        message = "Review the explanations and repository evidence, then try another assessment.";
    }

    if (unanswered > 0) {
        message += ` You left ${unanswered} question(s) unanswered.`;
    }

    setText("resultMessage", message);

    const review = $("answerReview");
    review.replaceChildren();

    const results = Array.isArray(report.results)
        ? report.results
        : [];

    if (!results.length) {
        review.textContent = "No answer review was returned by the backend.";
        return;
    }

    results.forEach((result, index) => {
        const item = document.createElement("div");
        item.className = "review-item";

        const heading = document.createElement("strong");
        heading.textContent =
            `${index + 1}. ${result.question || "Question"}`;

        const status = document.createElement("div");

        status.className = result.is_correct
            ? "review-correct"
            : "review-wrong";

        if (result.is_correct) {
            status.textContent =
                `Your answer: ${result.selected_answer || "Selected"} · Correct`;
        } else if (result.selected_answer) {
            status.textContent =
                `Your answer: ${result.selected_answer} · Correct answer: ${result.correct_answer || "Unavailable"}`;
        } else {
            status.textContent =
                `Not answered · Correct answer: ${result.correct_answer || "Unavailable"}`;
        }

        const explanation = document.createElement("p");
        explanation.textContent =
            result.explanation || "No explanation was provided.";

        item.append(heading, status, explanation);

        if (result.evidence) {
            const evidence = document.createElement("p");
            evidence.className = "assessment-evidence";

            const source = result.evidence.source || "Unknown source";
            const target = result.evidence.target || "Unknown target";
            const kind = result.evidence.kind || "relationship";

            evidence.textContent =
                `Graph evidence: ${source} → ${target} (${kind})`;

            item.appendChild(evidence);
        }

        review.appendChild(item);
    });
}

function resetAssessmentInterface() {
    $("assessmentResult").classList.add("hidden");
    $("assessmentQuiz").classList.add("hidden");
    $("assessmentIntro").classList.remove("hidden");

    $("submitAssessment").disabled = false;
    $("previousQuestion").disabled = true;

    setText("resultScore", "0/10");
    setText("resultCorrect", "0");
    setText("resultWrong", "0");
    setText("resultPercent", "0%");
    setText("resultMessage", "Your assessment has been completed.");

    $("answerReview").replaceChildren();

    setText(
        "reportScore",
        latestAssessment ? `${latestAssessment.percentage}%` : "Not attempted"
    );

    setText(
        "reportAssessmentText",
        latestAssessment
            ? `${latestAssessment.correct} correct out of ${latestAssessment.total} questions.`
            : "Complete an assessment to see your score here."
    );
}

function resetAssessment() {
    assessmentQuestions = [];
    assessmentAnswers = {};
    assessmentIndex = 0;
    latestAssessment = null;
    assessmentSubmitting = false;

    resetAssessmentInterface();

    showToast("Assessment reset. Start again when ready.");
}

$("startAssessment").addEventListener("click", startAssessment);

$("previousQuestion").addEventListener("click", () => {
    moveQuestion(-1);
});

$("nextQuestion").addEventListener("click", () => {
    moveQuestion(1);
});

$("submitAssessment").addEventListener("click", submitAssessment);
$("retakeAssessment").addEventListener("click", resetAssessment);

/* =========================================
   CORRECTIONS
========================================= */

function populateCorrectionSelectors() {
    const nodes = graphData?.nodes || [];

    const source = $("correctionSource");
    const target = $("correctionTarget");

    source.replaceChildren();
    target.replaceChildren();

    nodes.forEach(node => {
        const label =
            `${getNodeName(node)} · ${node.file_path || "Unknown file"}`;

        [source, target].forEach(select => {
            const option = document.createElement("option");
            option.value = node.id;
            option.textContent = label;
            select.appendChild(option);
        });
    });

    const edgeSelect = $("removeEdgeSelect");
    edgeSelect.replaceChildren();

    (graphData?.edges || []).forEach(edge => {
        const option = document.createElement("option");
        option.value = edge.id;
        option.textContent =
            `${edge.kind}: ${edge.source} → ${edge.target}`;

        edgeSelect.appendChild(option);
    });
}

async function loadCorrectionData() {
    if (!graphData) return;

    populateCorrectionSelectors();

    try {
        const data = await api(API.history);
        renderCorrectionHistory(data.history || []);
    } catch (error) {
        $("correctionHistory").textContent =
            `Could not load correction history: ${error.message}`;
    }
}

function renderCorrectionHistory(history) {
    const container = $("correctionHistory");
    container.replaceChildren();

    if (!history.length) {
        container.textContent = "No corrections have been recorded.";
        container.classList.add("empty-state");
        return;
    }

    container.classList.remove("empty-state");

    history.slice().reverse().forEach(entry => {
        const item = document.createElement("div");
        item.className = "history-item";

        const heading = document.createElement("strong");
        heading.textContent =
            entry.action || entry.operation || "Correction";

        const detail = document.createElement("div");
        detail.textContent =
            entry.reason || entry.description || "No reason provided.";

        item.append(heading, detail);
        container.appendChild(item);
    });
}

function showCorrectionMessage(message, success = true) {
    const element = $("correctionMessage");

    element.textContent = message;
    element.className =
        `alert ${success ? "alert-success" : "alert-error"}`;

    element.classList.remove("hidden");
}

$("addCorrectionForm").addEventListener("submit", async event => {
    event.preventDefault();

    const source = $("correctionSource").value;
    const target = $("correctionTarget").value;

    if (!source || !target || source === target) {
        showCorrectionMessage(
            "Choose two different code elements.",
            false
        );
        return;
    }

    try {
        await api(API.corrections, {
            method: "POST",
            body: JSON.stringify({
                action: "add",
                source,
                target,
                kind: $("correctionKind").value,
                confidence_tier: "C",
                reason: $("correctionReason").value.trim()
            })
        });

        $("correctionReason").value = "";

        await loadDashboardData();
        await loadCorrectionData();

        showCorrectionMessage("Relationship added successfully.");

    } catch (error) {
        showCorrectionMessage(error.message, false);
    }
});

$("removeCorrectionForm").addEventListener("submit", async event => {
    event.preventDefault();

    const edgeId = $("removeEdgeSelect").value;

    if (!edgeId) {
        showCorrectionMessage(
            "Choose a relationship to remove.",
            false
        );
        return;
    }

    try {
        await api(API.corrections, {
            method: "POST",
            body: JSON.stringify({
                action: "remove",
                edge_id: edgeId,
                reason: $("removeReason").value.trim()
            })
        });

        $("removeReason").value = "";

        await loadDashboardData();
        await loadCorrectionData();

        showCorrectionMessage("Relationship removed successfully.");

    } catch (error) {
        showCorrectionMessage(error.message, false);
    }
});

$("undoCorrection").addEventListener("click", async () => {
    try {
        await api(API.undo, {
            method: "POST",
            body: JSON.stringify({})
        });

        await loadDashboardData();
        await loadCorrectionData();

        showCorrectionMessage("Last correction undone.");

    } catch (error) {
        showCorrectionMessage(error.message, false);
    }
});

/* =========================================
   REPORTS
========================================= */

function renderReport() {
    const nodes = graphData?.nodes || [];
    const edges = graphData?.edges || [];

    const files = new Set(
        nodes.map(node => node.file_path).filter(Boolean)
    );

    const languages = getLanguageCounts();

    setText(
        "reportRepository",
        activeRepository?.full_name || "Not loaded"
    );

    setText("reportNodes", formatNumber(nodes.length));
    setText("reportEdges", formatNumber(edges.length));

    setText(
        "reportFiles",
        formatNumber(activeRepository?.supported_file_count ?? files.size)
    );

    setText("reportLanguages", Object.keys(languages).length);

    if (latestAssessment) {
        setText(
            "reportScore",
            `${latestAssessment.percentage}%`
        );

        setText(
            "reportAssessmentText",
            `${latestAssessment.correct} correct, ${latestAssessment.incorrect} incorrect and ${latestAssessment.unanswered} unanswered out of ${latestAssessment.total} questions.`
        );
    } else {
        setText("reportScore", "Not attempted");

        setText(
            "reportAssessmentText",
            "Complete an assessment to see your score here."
        );
    }
}

/* =========================================
   INITIALIZATION
========================================= */

async function initialize() {
    const online = await checkBackend();

    if (!online) {
        showToast("Start the RepoAtlas backend to load repository data.");
        return;
    }

    try {
        const active = await api(API.active);

        if (active.loaded) {
            await loadDashboardData();
            showToast("Previous repository analysis loaded.");
        }

    } catch (error) {
        console.error("Initialization:", error);
    }
}

initialize();
