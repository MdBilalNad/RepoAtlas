
const API = {
    graph: "/api/graph",
    questions: "/api/questions",
    history: "/api/corrections/history",
    corrections: "/api/corrections",
    undo: "/api/corrections/undo",
    regenerate: "/api/questions/regenerate",
    save: "/api/save"
};

const SVG_NS = "http://www.w3.org/2000/svg";

let graphData = null;
let questionData = [];
let historyData = [];
let selectedElement = null;
let zoomLevel = 1;
let affectedQuestionIds = [];

const elements = {
    nodeCount: document.getElementById("nodeCount"),
    edgeCount: document.getElementById("edgeCount"),
    questionCount: document.getElementById("questionCount"),
    correctionCount: document.getElementById("correctionCount"),
    graphSvg: document.getElementById("graphSvg"),
    graphContent: document.getElementById("graphContent"),
    graphMessage: document.getElementById("graphMessage"),
    detailsContent: document.getElementById("detailsContent"),
    questionList: document.getElementById("questionList"),
    historyList: document.getElementById("historyList"),
    searchInput: document.getElementById("searchInput"),
    edgeFilter: document.getElementById("edgeFilter"),
    refreshBtn: document.getElementById("refreshBtn"),
    zoomIn: document.getElementById("zoomIn"),
    zoomOut: document.getElementById("zoomOut"),
    resetZoom: document.getElementById("resetZoom"),
    undoBtn: document.getElementById("undoBtn")
};

function createSvgElement(tag, attributes = {}) {
    const element = document.createElementNS(SVG_NS, tag);

    for (const [key, value] of Object.entries(attributes)) {
        element.setAttribute(key, String(value));
    }

    return element;
}

function createElement(tag, className, text) {
    const element = document.createElement(tag);

    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;

    return element;
}

async function apiRequest(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...(options.headers || {})
        }
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(data.detail || `Request failed: ${response.status}`);
    }

    return data;
}

function getNodeLabel(node) {
    return `${node.file_path}.${node.name}`;
}

function getNodeColor(node) {
    return node.kind === "module" ? "#263c52" : "#183f3a";
}

function getEdgeColor(edge) {
    if (edge.kind === "call") return "#64b5a1";
    if (edge.kind === "import") return "#8da7d5";
    return "#718096";
}

function updateZoom() {
    elements.graphContent.setAttribute(
        "transform",
        `scale(${zoomLevel})`
    );
}

function calculateLayout(graph) {
    const modules = graph.nodes
        .filter(node => node.kind === "module")
        .sort((a, b) => a.file_path.localeCompare(b.file_path));

    const functions = graph.nodes.filter(
        node => node.kind === "function"
    );

    const positions = new Map();
    const columns = 4;
    const columnWidth = 340;
    const rowHeight = 360;

    modules.forEach((module, index) => {
        const column = index % columns;
        const row = Math.floor(index / columns);

        const x = 70 + column * columnWidth;
        const y = 55 + row * rowHeight;

        positions.set(module.id, {
            x: x + 110,
            y,
            width: 220,
            height: 48
        });

        const moduleFunctions = functions
            .filter(fn => fn.file_path === module.file_path)
            .sort((a, b) => a.start_line - b.start_line);

        moduleFunctions.forEach((fn, functionIndex) => {
            positions.set(fn.id, {
                x: x + 110,
                y: y + 90 + functionIndex * 82,
                width: 230,
                height: 56
            });
        });
    });

    const rows = Math.ceil(modules.length / columns);

    return {
        positions,
        width: columns * columnWidth + 100,
        height: Math.max(500, rows * rowHeight + 80)
    };
}

function drawGraph() {
    if (!graphData) return;

    const searchTerm = elements.searchInput.value
        .trim()
        .toLowerCase();

    const edgeType = elements.edgeFilter.value;

    const layout = calculateLayout(graphData);
    const positions = layout.positions;

    elements.graphContent.replaceChildren();

    elements.graphSvg.setAttribute(
        "viewBox",
        `0 0 ${layout.width} ${layout.height}`
    );

    elements.graphSvg.setAttribute(
        "width",
        layout.width
    );

    elements.graphSvg.setAttribute(
        "height",
        layout.height
    );

    const visibleNodes = graphData.nodes.filter(node => {
        if (!searchTerm) return true;

        return (
            node.name.toLowerCase().includes(searchTerm) ||
            node.file_path.toLowerCase().includes(searchTerm)
        );
    });

    const visibleNodeIds = new Set(
        visibleNodes.map(node => node.id)
    );

    const visibleEdges = graphData.edges.filter(edge => {
        const typeMatches =
            edgeType === "all" || edge.kind === edgeType;

        const endpointsMatch =
            visibleNodeIds.has(edge.source) &&
            visibleNodeIds.has(edge.target);

        return typeMatches && endpointsMatch;
    });

    // Draw relationships first so nodes appear above them.
    for (const edge of visibleEdges) {
        const source = positions.get(edge.source);
        const target = positions.get(edge.target);

        if (!source || !target) continue;

        const x1 = source.x + source.width / 2;
        const y1 = source.y + source.height / 2;
        const x2 = target.x + target.width / 2;
        const y2 = target.y + target.height / 2;

        const curve = Math.max(35, Math.abs(y2 - y1) * 0.35);

        const path = createSvgElement("path", {
            d: `M ${x1} ${y1} C ${x1 + curve} ${y1}, ${x2 + curve} ${y2}, ${x2} ${y2}`,
            fill: "none",
            stroke: getEdgeColor(edge),
            "stroke-width": selectedElement?.id === edge.id ? 4 : 2,
            "stroke-opacity": 0.8,
            "stroke-dasharray":
                edge.confidence_tier === "A" ? "none" : "7 5",
            class: "graph-edge"
        });

        path.style.cursor = "pointer";

        path.addEventListener("click", () => {
            inspectEdge(edge);
        });

        elements.graphContent.appendChild(path);
    }

    // Draw nodes.
    for (const node of visibleNodes) {
        const position = positions.get(node.id);
        if (!position) continue;

        const group = createSvgElement("g", {
            class: "graph-node"
        });

        group.style.cursor = "pointer";

        const isSelected = selectedElement?.id === node.id;

        const rect = createSvgElement("rect", {
            x: position.x,
            y: position.y,
            width: position.width,
            height: position.height,
            rx: 9,
            fill: getNodeColor(node),
            stroke: isSelected ? "#f4c56a" : "#496277",
            "stroke-width": isSelected ? 3 : 1.5
        });

        const name = createSvgElement("text", {
            x: position.x + 12,
            y: position.y + 22,
            fill: "#f1f5f9",
            "font-size": 13,
            "font-weight": 600
        });

        name.textContent = node.name;

        const subtitle = createSvgElement("text", {
            x: position.x + 12,
            y: position.y + 39,
            fill: "#a8b8c8",
            "font-size": 10
        });

        subtitle.textContent =
            node.kind === "module"
                ? "MODULE"
                : `${node.file_path} · L${node.start_line}`;

        group.append(rect, name, subtitle);

        group.addEventListener("click", () => {
            inspectNode(node);
        });

        elements.graphContent.appendChild(group);
    }

    elements.graphMessage.textContent =
        `${visibleNodes.length} nodes · ${visibleEdges.length} visible relationships`;

    elements.graphMessage.style.display = "block";

    updateZoom();
}

function showEmptyDetails(title, description) {
    elements.detailsContent.replaceChildren();

    const heading = createElement("h4", "", title);
    const paragraph = createElement("p", "", description);

    elements.detailsContent.append(heading, paragraph);
}

async function inspectNode(node) {
    selectedElement = node;
    drawGraph();

    try {
        const details = await apiRequest(
            `/api/nodes/${encodeURIComponent(node.id)}`
        );

        elements.detailsContent.replaceChildren();

        elements.detailsContent.append(
            createElement("span", "tag", "NODE"),
            createElement("h3", "", node.name),
            createElement("p", "", node.file_path),
            createElement("p", "", `Type: ${node.kind}`),
            createElement(
                "p",
                "",
                `Lines: ${node.start_line}-${node.end_line}`
            )
        );

        const relationships = details.relationships || [];

        elements.detailsContent.append(
            createElement("h4", "", "Relationships"),
            createElement(
                "p",
                "",
                `${relationships.length} connected relationships`
            )
        );

        for (const relationship of relationships) {
            const item = createElement(
                "button",
                "detail-link",
                `${relationship.kind}: ${relationship.id}`
            );

            item.addEventListener("click", () => {
                inspectEdge(relationship);
            });

            elements.detailsContent.appendChild(item);
        }

        addEdgeCreationForm(node);

    } catch (error) {
        showEmptyDetails("Inspector error", error.message);
    }
}

async function inspectEdge(edge) {
    selectedElement = edge;
    drawGraph();

    try {
        const details = await apiRequest(
            `/api/edges/${encodeURIComponent(edge.id)}`
        );

        elements.detailsContent.replaceChildren();

        elements.detailsContent.append(
            createElement("span", "tag", "RELATIONSHIP"),
            createElement("h3", "", edge.kind),
            createElement("p", "", `ID: ${edge.id}`),
            createElement(
                "p",
                "",
                `Confidence: ${edge.confidence_tier}`
            )
        );

        if (details.source_node && details.target_node) {
            elements.detailsContent.append(
                createElement(
                    "p",
                    "",
                    `From: ${getNodeLabel(details.source_node)}`
                ),
                createElement(
                    "p",
                    "",
                    `To: ${getNodeLabel(details.target_node)}`
                )
            );
        }

        const removeButton = createElement(
            "button",
            "danger-button",
            "Remove relationship"
        );

        removeButton.addEventListener("click", () => {
            removeRelationship(edge);
        });

        elements.detailsContent.appendChild(removeButton);

    } catch (error) {
        showEmptyDetails("Inspector error", error.message);
    }
}

function addEdgeCreationForm(selectedNode) {
    const section = createElement("div", "correction-form");
    section.appendChild(createElement("h4", "", "Add relationship"));

    const targetSelect = document.createElement("select");

    for (const node of graphData.nodes) {
        if (node.id === selectedNode.id) continue;

        const option = document.createElement("option");
        option.value = node.id;
        option.textContent = getNodeLabel(node);
        targetSelect.appendChild(option);
    }

    const kindSelect = document.createElement("select");

    for (const kind of ["call", "import", "contains", "inheritance"]) {
        const option = document.createElement("option");
        option.value = kind;
        option.textContent = kind;
        kindSelect.appendChild(option);
    }

    const reasonInput = document.createElement("input");
    reasonInput.placeholder = "Reason for correction";

    const addButton = createElement(
        "button",
        "secondary-button",
        "Add relationship"
    );

    addButton.addEventListener("click", async () => {
        if (!reasonInput.value.trim()) {
            alert("Please provide a correction reason.");
            return;
        }

        await submitCorrection({
            action: "add_edge",
            source: selectedNode.id,
            target: targetSelect.value,
            kind: kindSelect.value,
            confidence_tier: "B",
            reason: reasonInput.value.trim(),
            corrected_by: "developer"
        });
    });

    section.append(
        targetSelect,
        kindSelect,
        reasonInput,
        addButton
    );

    elements.detailsContent.appendChild(section);
}

async function removeRelationship(edge) {
    const reason = prompt("Why should this relationship be removed?");

    if (!reason || !reason.trim()) return;

    await submitCorrection({
        action: "remove_edge",
        edge_id: edge.id,
        reason: reason.trim(),
        corrected_by: "developer"
    });
}

async function submitCorrection(correction) {
    try {
        const result = await apiRequest(API.corrections, {
            method: "POST",
            body: JSON.stringify(correction)
        });

        affectedQuestionIds = result.affected_questions || [];

        await loadDashboard();

        showEmptyDetails(
            "Correction applied",
            `${result.record?.action || correction.action} completed. ` +
            `${affectedQuestionIds.length} questions may be affected.`
        );

        if (affectedQuestionIds.length > 0) {
            addRegenerationButton();
        }

        alert("Correction applied successfully.");

    } catch (error) {
        alert(`Correction failed: ${error.message}`);
    }
}

function addRegenerationButton() {
    const button = createElement(
        "button",
        "secondary-button",
        "Regenerate affected questions"
    );

    button.addEventListener("click", regenerateQuestions);

    elements.detailsContent.appendChild(button);
}

async function regenerateQuestions() {
    if (!affectedQuestionIds.length) return;

    try {
        const result = await apiRequest(API.regenerate, {
            method: "POST",
            body: JSON.stringify({
                question_ids: affectedQuestionIds
            })
        });

        await loadQuestions();

        showEmptyDetails(
            "Regeneration complete",
            `${result.regenerated.length} replacement questions created. ` +
            `${result.removed.length} original questions removed.`
        );

        if (result.removed.length > result.regenerated.length) {
            elements.detailsContent.appendChild(
                createElement(
                    "p",
                    "warning-text",
                    "Some questions had no valid replacements. The question bank is smaller."
                )
            );
        }

        affectedQuestionIds = [];

    } catch (error) {
        alert(`Regeneration failed: ${error.message}`);
    }
}

async function loadGraph() {
    const graph = await apiRequest(API.graph);

    graphData = graph;

    elements.nodeCount.textContent =
        graph.summary?.total_nodes ?? graph.nodes.length;

    elements.edgeCount.textContent =
        graph.summary?.total_edges ?? graph.edges.length;

    drawGraph();
}

async function loadQuestions() {
    const data = await apiRequest(API.questions);

    questionData = data.questions || [];

    elements.questionCount.textContent =
        data.total ?? questionData.length;

    elements.questionList.replaceChildren();

    if (!questionData.length) {
        elements.questionList.textContent = "No questions available.";
        return;
    }

    for (const question of questionData) {
        const item = createElement("article", "question-item");

        item.append(
            createElement(
                "strong",
                "",
                `${question.id} | ${question.family}`
            ),
            createElement("p", "", question.question)
        );

        elements.questionList.appendChild(item);
    }
}

async function loadHistory() {
    const data = await apiRequest(API.history);

    historyData = data.history || [];

    elements.correctionCount.textContent =
        historyData.filter(item => !item.reversed).length;

    elements.historyList.replaceChildren();

    if (!historyData.length) {
        elements.historyList.textContent = "No corrections yet.";
        return;
    }

    for (const record of [...historyData].reverse()) {
        const item = createElement("article", "history-item");

        item.append(
            createElement(
                "strong",
                "",
                `${record.action || "Correction"} · ${record.id || ""}`
            ),
            createElement(
                "p",
                "",
                record.reason || "No reason provided."
            ),
            createElement(
                "span",
                "history-status",
                record.reversed ? "Undone" : "Active"
            )
        );

        elements.historyList.appendChild(item);
    }
}

async function loadDashboard() {
    elements.graphMessage.textContent = "Loading repository graph...";
    elements.graphMessage.style.display = "block";

    try {
        await Promise.all([
            loadGraph(),
            loadQuestions(),
            loadHistory()
        ]);
    } catch (error) {
        elements.graphMessage.textContent =
            `Could not load dashboard: ${error.message}`;

        showEmptyDetails("Loading failed", error.message);
        console.error("RepoAtlas loading error:", error);
    }
}

async function undoCorrection() {
    try {
        await apiRequest(API.undo, {
            method: "POST",
            body: JSON.stringify({})
        });

        selectedElement = null;

        await loadDashboard();

        showEmptyDetails(
            "Last correction undone",
            "The previous graph state has been restored."
        );

    } catch (error) {
        alert(`Undo failed: ${error.message}`);
    }
}

async function saveChanges() {
    try {
        await apiRequest(API.save, {
            method: "POST",
            body: JSON.stringify({})
        });

        alert("Corrected graph, history, and question bank saved.");

    } catch (error) {
        alert(`Save failed: ${error.message}`);
    }
}

function initializeControls() {
    elements.refreshBtn?.addEventListener("click", loadDashboard);

    elements.searchInput?.addEventListener("input", drawGraph);

    elements.edgeFilter?.addEventListener("change", drawGraph);

    elements.zoomIn?.addEventListener("click", () => {
        zoomLevel = Math.min(zoomLevel + 0.15, 2.5);
        updateZoom();
    });

    elements.zoomOut?.addEventListener("click", () => {
        zoomLevel = Math.max(zoomLevel - 0.15, 0.4);
        updateZoom();
    });

    elements.resetZoom?.addEventListener("click", () => {
        zoomLevel = 1;
        updateZoom();
    });

    elements.undoBtn?.addEventListener("click", undoCorrection);

    const saveButton = createElement(
        "button",
        "secondary-button",
        "Save changes"
    );

    saveButton.addEventListener("click", saveChanges);

    document.querySelector(".history-panel .panel-header")
        ?.appendChild(saveButton);
}

initializeControls();
loadDashboard();
