
// ClauseLens 2.0 - Frontend application

const API_BASE = window.location.port === "5500"
    ? `http://${window.location.hostname}:8000`
    : "";
/**
 * Send API requests with the anonymous visitor session cookie.
 */
function apiFetch(url, options = {}) {
    return fetch(url, {
        ...options,
        credentials: "include"
    });
}
const elements = {
    form: document.getElementById("upload-form"),
    file: document.getElementById("contract-file"),
    dropZone: document.getElementById("drop-zone"),
    fileInfo: document.getElementById("file-info"),
    analyzeButton: document.getElementById("analyze-button"),
    error: document.getElementById("error-message"),
    loading: document.getElementById("loading-card"),
    results: document.getElementById("results-section"),
    apiStatus: document.getElementById("api-status"),
    searchForm: document.getElementById("search-form"),
    searchQuery: document.getElementById("search-query"),
    searchButton: document.getElementById("search-button"),
    searchStatus: document.getElementById("search-status"),
    searchResults: document.getElementById("search-results"),
    qnaForm: document.getElementById("qna-form"),
    qnaQuestion: document.getElementById("qna-question"),
    qnaButton: document.getElementById("qna-button"),
    qnaStatus: document.getElementById("qna-status"),
    qnaAnswer: document.getElementById("qna-answer"),
    qnaCitations: document.getElementById("qna-citations"),
    qnaClearButton: document.getElementById("qna-clear-button"),
};

let selectedFile = null;
let latestAnalysisData = null;
let qnaConversation = [];
let qnaConversationAnalysisId = null;
const initialConstellationMarkup =
    document.getElementById("constellation-graph").innerHTML;

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);
}
async function loadContractLibrary(search = "") {
    const libraryList = document.getElementById("library-list");
    const libraryCount = document.getElementById("library-count");

    libraryList.innerHTML = '<p class="empty-state">Loading contracts...</p>';

    try {
        const params = new URLSearchParams();

        if (search.trim()) {
            params.set("q", search.trim());
        }

        const response = await apiFetch(
            `${API_BASE}/api/analyses?${params.toString()}`
        );

        if (!response.ok) {
            throw new Error("Unable to load contract library.");
        }

        const data = await response.json();
        const analyses = data.analyses || [];

        libraryCount.textContent = `${analyses.length} CONTRACTS`;

        if (!analyses.length) {
            libraryList.innerHTML =
                '<p class="empty-state">No saved contracts found.</p>';
            return;
        }

        libraryList.innerHTML = analyses.map(item => `
            <article class="library-card">
                <h3>${escapeHTML(item.filename || "Untitled contract")}</h3>
                <p>${escapeHTML(item.summary || "No summary available.")}</p>
                <p>
                    Analysis ID: ${item.id}
                    Â· ${escapeHTML(item.created_at || "Date unavailable")}
                </p>
                <p>High-risk findings: ${Number(item.high_flags || 0)}</p>

                <div class="library-actions">
                    <button
                        type="button"
                        class="open-analysis"
                        data-id="${Number(item.id)}">
                        Open analysis
                    </button>

                    <button
                        type="button"
                        class="delete-analysis"
                        data-id="${Number(item.id)}">
                        Delete
                    </button>
                </div>
            </article>
        `).join("");

    } catch (error) {
        libraryCount.textContent = "LIBRARY UNAVAILABLE";
        libraryList.innerHTML =
            '<p class="empty-state">Unable to load contracts. Please try refreshing.</p>';

        console.error("Contract library:", error);
    }
}
async function openSavedAnalysis(analysisId) {
    try {
        const response = await apiFetch(
            `${API_BASE}/api/analyses/${analysisId}`
        );

        if (!response.ok) {
            throw new Error("Unable to open saved analysis.");
        }

        const data = await response.json();

        latestAnalysisData = data;

        renderResults(data);

        showToast("Saved contract opened successfully");

    } catch (error) {
        showError(error.message || "Unable to open saved analysis.");
    }
} 
async function deleteSavedAnalysis(analysisId) {
    const confirmed = window.confirm(
        "Are you sure you want to permanently delete this contract analysis?"
    );

    if (!confirmed) return;

    try {
        const response = await apiFetch(
            `${API_BASE}/api/analyses/${analysisId}`,
            { method: "DELETE" }
        );

        if (!response.ok) {
            throw new Error("Unable to delete contract.");
        }

        if (
            latestAnalysisData &&
            Number(latestAnalysisData.analysis_id) === Number(analysisId)
        ) {
            latestAnalysisData = null;
            elements.results.classList.add("hidden");
        }

        await loadContractLibrary(
            document.getElementById("library-search").value
        );

        showToast("Contract deleted successfully");

    } catch (error) {
        showError(error.message || "Unable to delete contract.");
    }
}

function showError(message) {
    elements.error.textContent = message;
    elements.error.classList.add("visible");
}

function clearError() {
    elements.error.textContent = "";
    elements.error.classList.remove("visible");
}

function setLoading(isLoading) {
    elements.analyzeButton.disabled = isLoading;
    elements.analyzeButton.innerHTML = isLoading
        ? "Analyzing..."
        : 'Analyze Contract <span>â†’</span>';

    elements.loading.classList.toggle("hidden", !isLoading);
}

async function checkAPI() {
    try {
        const response = await apiFetch(`${API_BASE}/health`);
        if (!response.ok) throw new Error("API unavailable");

        elements.apiStatus.textContent = "Connected";
        elements.apiStatus.style.color = "#43d6a0";
    } catch {
        elements.apiStatus.textContent = "Disconnected";
        elements.apiStatus.style.color = "#ff777f";
    }
}

function selectFile(file) {
    if (!file) return;

    const allowedExtensions = [".pdf", ".docx", ".txt"];
    const extension = file.name.toLowerCase().slice(file.name.lastIndexOf("."));

    if (!allowedExtensions.includes(extension)) {
        selectedFile = null;
        elements.file.value = "";
        elements.fileInfo.textContent = "Unsupported file type";
        showError("Please select a PDF, DOCX or TXT file.");
        return;
    }

    if (file.size > 15 * 1024 * 1024) {
        selectedFile = null;
        elements.file.value = "";
        elements.fileInfo.textContent = "File exceeds 15 MB";
        showError("The maximum permitted file size is 15 MB.");
        return;
    }

    selectedFile = file;
    elements.fileInfo.textContent =
        `${file.name} Â· ${(file.size / 1024 / 1024).toFixed(2)} MB`;

    clearError();
}

elements.file.addEventListener("change", event => {
    selectFile(event.target.files[0]);
});

["dragenter", "dragover"].forEach(eventName => {
    elements.dropZone.addEventListener(eventName, event => {
        event.preventDefault();
        elements.dropZone.classList.add("dragging");
    });
});

["dragleave", "drop"].forEach(eventName => {
    elements.dropZone.addEventListener(eventName, event => {
        event.preventDefault();
        elements.dropZone.classList.remove("dragging");
    });
});

elements.dropZone.addEventListener("drop", event => {
    const file = event.dataTransfer.files[0];
    if (!file) return;

    selectFile(file);

    // Keep the selected file in the form input too.
    const transfer = new DataTransfer();
    transfer.items.add(file);
    elements.file.files = transfer.files;
});

function renderStats(data) {
    const flags = Array.isArray(data.flags) ? data.flags : [];
    const findings = Array.isArray(data.findings) ? data.findings : [];
    const stats = data.stats || {};

    const high = flags.filter(
        flag => String(flag.severity || "").toLowerCase() === "high"
    ).length;

    const medium = flags.filter(
        flag => String(flag.severity || "").toLowerCase() === "medium"
    ).length;

    document.getElementById("stat-findings").textContent = flags.length;
    const workspaceFindings = document.getElementById("workspace-findings");
    const workspaceHigh = document.getElementById("workspace-high");
    const workspaceVerified = document.getElementById("workspace-verified");
    const workspaceStatus = document.getElementById("workspace-review-status");
    if (workspaceFindings) workspaceFindings.textContent = flags.length;
    if (workspaceHigh) workspaceHigh.textContent = high;
    if (workspaceVerified) workspaceVerified.textContent = stats.verified ?? "â€”";
    if (workspaceStatus) workspaceStatus.textContent = "REVIEW COMPLETE";
    document.getElementById("stat-high").textContent = high;
    document.getElementById("stat-medium").textContent = medium;
    document.getElementById("stat-verified").textContent =
        stats.verified ?? "â€”";

    document.getElementById("flag-count").textContent =
        `${flags.length} finding${flags.length === 1 ? "" : "s"}`;

    // The findings count is the number of policy/risk flags.
    document.getElementById("stat-findings").title =
        `${findings.length} extracted clauses`;
}

function renderChecks(checks) {
    const body = document.getElementById("checks-body");

    if (!Array.isArray(checks) || checks.length === 0) {
        body.innerHTML = '<tr><td colspan="5">No compliance checks returned.</td></tr>';
        return;
    }

    body.innerHTML = checks.map(check => {
        const status = String(check.status || "UNKNOWN").toUpperCase();
        const statusClass = {
            PASS: "status-pass",
            WARN: "status-warn",
            FAIL: "status-fail"
        }[status] || "status-warn";

        return `
            <tr>
                <td><strong>${escapeHTML(check.category)}</strong></td>
                <td>${escapeHTML(check.rule)}</td>
                <td>${escapeHTML(check.contract)}</td>
                <td><span class="status ${statusClass}">${escapeHTML(status)}</span></td>
                <td>${escapeHTML(check.flags ?? 0)}</td>
            </tr>
        `;
    }).join("");
}

function renderFindings(flags) {
    const container = document.getElementById("findings-list");

    if (!Array.isArray(flags) || flags.length === 0) {
        container.innerHTML =
            '<p class="empty-state">No policy risk flags were detected.</p>';
        return;
    }

    const activeFlags = flags.filter(flag => !flag.dismissed);

    if (activeFlags.length === 0) {
        container.innerHTML =
            '<p class="empty-state">There are no active findings.</p>';
        return;
    }

    container.innerHTML = activeFlags.map((flag, index) => {
        const severity = String(flag.severity || "Low").toLowerCase();
        const severityClass = ["high", "medium", "low"].includes(severity)
            ? `severity-${severity}`
            : "severity-low";

        const location = [
            flag.page ? `Page ${flag.page}` : "",
            flag.section ? `Section ${flag.section}` : ""
        ].filter(Boolean).join(" Â· ");

        return `
            <article class="finding-card">
                <div class="finding-top">
                    <div>
                        <h3>${index + 1}. ${escapeHTML(flag.rule || "Risk finding")}</h3>
                        <p>${escapeHTML(flag.message || "No additional explanation provided.")}</p>
                    </div>
                    <span class="severity ${severityClass}">
                        ${escapeHTML(flag.severity || "Low")}
                    </span>
                </div>

                ${flag.quote ? `
                    <div class="evidence">
                        <strong>Contract evidence ${location ? `Â· ${escapeHTML(location)}` : ""}</strong>
                        ${escapeHTML(flag.quote)}
                    </div>
                ` : ""}

                ${flag.suggestion ? `
                    <div class="recommendation">
                        <strong>Recommended amendment</strong>
                        ${escapeHTML(flag.custom_suggestion || flag.suggestion)}
                    </div>
                ` : ""}
            </article>
        `;
    }).join("");
}

function renderClauses(findings) {
    const container = document.getElementById("clauses-list");

    if (!Array.isArray(findings) || findings.length === 0) {
        container.innerHTML =
            '<p class="empty-state">No extracted clauses were returned.</p>';
        return;
    }

    container.innerHTML = findings.map(item => {
        const type = item.type || item.category || "Detected clause";
        const value = item.value;

        let displayValue = "";
        if (typeof value === "string" || typeof value === "number") {
            displayValue = String(value);
        } else if (value && typeof value === "object") {
            displayValue = Object.entries(value)
                .map(([key, val]) => `${key}: ${typeof val === "object" ? JSON.stringify(val) : val}`)
                .join(" Â· ");
        }

        return `
            <div class="clause-item">
                <strong>${escapeHTML(type.replaceAll("_", " "))}</strong>
                <span>${escapeHTML(displayValue || item.section || "Detected")}</span>
            </div>
        `;
    }).join("");
}


function renderReferenceWorkspace(data) {
    const flags = Array.isArray(data.flags) ? data.flags.filter(flag => !flag.dismissed) : [];
    const findings = Array.isArray(data.findings) ? data.findings : [];
    const high = flags.filter(f => String(f.severity || "").toLowerCase() === "high").length;
    const medium = flags.filter(f => String(f.severity || "").toLowerCase() === "medium").length;
    const low = Math.max(0, flags.length - high - medium);
    const filename = data.filename || "Uploaded contract";

    document.getElementById("masthead-filename").textContent = filename.toUpperCase();
    document.getElementById("masthead-subtitle").textContent = "CONTRACT REVIEW Â· EVIDENCE-GROUNDED ANALYSIS";
    document.getElementById("header-risk-score").textContent = String(flags.length);
    document.getElementById("header-risk-label").textContent = "RISK FLAGS";
    document.getElementById("header-audit-status").textContent = "REVIEWED";
    document.getElementById("header-time").textContent = `ANALYZED ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
    document.getElementById("stage-heading").textContent = "Contract evidence in focus";
    document.getElementById("stage-subheading").textContent = `${findings.length} extracted clause(s) Â· ${flags.length} risk finding(s)`;
    document.getElementById("stage-file-state").textContent = filename.toUpperCase();
    document.getElementById("paper-page").textContent = "VERIFIED EXCERPTS";
    document.getElementById("lens-score").textContent = String(flags.length);
    document.getElementById("lens-label").textContent = "RISK FLAGS";
    document.getElementById("diff-callout").querySelector("b").textContent =
        flags.length ? `${flags.length} finding(s) identified` : "No risk flags detected";
    document.getElementById("diff-callout").querySelector("p").textContent =
        flags.length ? "Review the highlighted evidence and proposed amendments below." :
            "No policy risk flags were returned. Review the extracted clauses and policy checks.";

    document.getElementById("rail-risk-profile").textContent =
        `${flags.length} Â· ${high ? "HIGH PRIORITY" : medium ? "MODERATE" : "REVIEWED"}`;
    document.getElementById("rail-clause-total").textContent = String(findings.length);
    document.getElementById("rail-critical-total").textContent = String(high);
    document.getElementById("density-total").textContent = String(flags.length);
    document.getElementById("critical-count").textContent = `${flags.length} FOUND`;
    document.getElementById("graph-empty").classList.add("dismissed");

    // The node map visualizes the detected findings. Lines are a visual grouping,
    // not an inferred legal relationship between clauses.
    const svg = document.getElementById("constellation-graph");
    const palette = { high: "#d2a04a", medium: "#c8ad69", low: "#6fa88a" };
    const shortLabel = value => String(value || "Clause").replace(/&/g, "&amp;").replace(/</g, "&lt;").slice(0, 19);
    const points = flags.slice(0, 9).map((flag, i) => {
        const angle = (Math.PI * 2 * i / Math.max(1, Math.min(flags.length, 9))) - Math.PI / 2;
        const radius = i % 2 ? 105 : 145;
        return { x: 150 + Math.cos(angle) * radius * .72, y: 190 + Math.sin(angle) * radius, flag };
    });
    if (points.length) {
        const center = { x: 150, y: 190 };
        const links = points.map(p => `<line x1="${center.x}" y1="${center.y}" x2="${p.x.toFixed(1)}" y2="${p.y.toFixed(1)}"/>`).join("");
        const nodes = points.map(p => {
            const sev = String(p.flag.severity || "low").toLowerCase();
            const color = palette[sev] || palette.low;
            return `<g><circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="8" fill="${color}" stroke="#eee9d9" stroke-width="1.5"/><circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="15" fill="none" stroke="${color}" opacity=".35"/><text x="${p.x.toFixed(1)}" y="${(p.y + 25).toFixed(1)}" text-anchor="middle" fill="#e8e9e1" font-size="8">${shortLabel(p.flag.rule)}</text></g>`;
        }).join("");
        svg.innerHTML = `<g class="graph-links">${links}</g><g><circle cx="150" cy="190" r="10" fill="#e2e3da"/><circle cx="150" cy="190" r="19" fill="none" stroke="#9aa29a" opacity=".6"/></g>${nodes}`;
    }

    // Build a small severity distribution matrix from real returned flags.
    const grid = document.getElementById("density-grid");
    const counts = { high, medium, low };
    grid.innerHTML = Array.from({ length: 25 }, (_, i) => {
        const sev = i < high ? "high" : i < high + medium ? "med" : i < high + medium + low ? "low" : "";
        return `<span class="density-cell ${sev}">${sev ? "<i></i>" : ""}</span>`;
    }).join("");

    const critical = [...flags].sort((a, b) => {
        const rank = { high: 0, medium: 1, low: 2 };
        return (rank[String(a.severity || "low").toLowerCase()] ?? 3) -
            (rank[String(b.severity || "low").toLowerCase()] ?? 3);
    }).slice(0, 4);
    const criticalContainer = document.getElementById("critical-clauses");
    criticalContainer.innerHTML = critical.length ? critical.map((flag, index) => {
        const severity = String(flag.severity || "Low").toLowerCase();
        const cls = ["high", "medium", "low"].includes(severity) ? `severity-${severity}` : "severity-low";
        const excerpt = flag.quote || flag.message || "No supporting excerpt returned.";
        return `<article class="critical-item"><h3>[${String(index + 1).padStart(2, "0")}] ${escapeHTML(flag.rule || "CONTRACT FINDING").toUpperCase()}</h3><span class="severity ${cls}">${escapeHTML(flag.severity || "Low")}</span><p>${escapeHTML(excerpt.slice(0, 190))}${excerpt.length > 190 ? "â€¦" : ""}</p></article>`;
    }).join("") : '<div class="critical-empty">No risk findings were returned by the analysis engine.</div>';

    const paper = document.getElementById("paper-evidence");
    const excerpts = flags.slice(0, 3);
    paper.innerHTML = excerpts.length
        ? `<h3>${escapeHTML(filename)}</h3>${excerpts.map((flag, i) => `<article><b>SECTION ${escapeHTML(flag.section || "NOT PROVIDED")} Â· ${escapeHTML(flag.rule || "FINDING")}</b><p>${escapeHTML(flag.quote || flag.message || "Evidence unavailable.")}</p></article>`).join("")}`
        : `<h3>${escapeHTML(filename)}</h3><article><b>ANALYSIS COMPLETE</b><p>No risk excerpts were returned. Consult the detected clauses and policy compliance results below.</p></article>`;
    document.getElementById("paper-placeholder").classList.add("hidden");
    paper.classList.remove("hidden");
    document.getElementById("results-section").classList.add("visible");
}

function renderResults(data) {
    document.getElementById("result-filename").textContent =
        data.filename || "Contract review";
    document.getElementById("result-date").textContent =
        `Analysis completed Â· ${new Date().toLocaleString()}`;
    document.getElementById("result-status").textContent =
        data.status || "Completed";
    document.getElementById("summary-text").textContent =
        data.summary || "Analysis completed. Review the findings below.";

    renderStats(data);
    renderChecks(data.checks);
    renderFindings(data.flags);
    renderClauses(data.findings);
    renderReferenceWorkspace(data);

    elements.results.classList.remove("hidden");
    elements.results.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function downloadReport(format, button) {
    if (!latestAnalysisData) {
        showError("Please analyze a contract before downloading a report.");
        return;
    }

    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = "Generating...";

    try {
        const response = await apiFetch(`${API_BASE}/api/export/${format}`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
    analysis_id: latestAnalysisData.analysis_id
})
        });

        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(
                errorData.detail || `Failed to generate ${format.toUpperCase()} report.`
            );
        }

        const blob = await response.blob();
        const fileURL = URL.createObjectURL(blob);

        const baseName = (latestAnalysisData.filename || "Contract")
            .replace(/\.[^.]+$/, "")
            .replace(/[<>:"/\\|?*\x00-\x1F]/g, "-")
            .trim() || "Contract";

        const link = document.createElement("a");
        link.href = fileURL;
        link.download = `ClauseLens-${baseName}-Report.${format}`;

        document.body.appendChild(link);
        link.click();
        link.remove();

        URL.revokeObjectURL(fileURL);
        clearError();

    } catch (error) {
        showError(error.message);
    } finally {
        button.disabled = false;
        button.textContent = originalText;
    }
}

function renderSearchResults(results) {
    if (!Array.isArray(results) || results.length === 0) {
        elements.searchResults.innerHTML = `
            <p class="empty-state">
                No matching clauses found. Try different keywords.
            </p>
        `;
        return;
    }

    elements.searchResults.innerHTML = results.map((item, index) => {
        const location = [
            item.page ? `Page ${item.page}` : "",
            item.section ? `Section: ${item.section}` : ""
        ].filter(Boolean).join(" Â· ");

        const matchedTerms = Array.isArray(item.matched_terms)
            ? item.matched_terms.join(", ")
            : "";

        return `
            <article class="search-result-card">
                <div class="search-result-heading">
                    <strong>Result ${index + 1}</strong>
                    <span class="relevance-score">
                        Relevance: ${(Number(item.score) || 0).toFixed(2)}
                    </span>
                </div>

                <div class="search-result-location">
                    ${escapeHTML(location || "Location unavailable")}
                </div>

                <p class="search-evidence">
                    ${escapeHTML(item.text || "No evidence text available.")}
                </p>

                ${matchedTerms ? `
                    <div class="matched-terms">
                        Matched terms: ${escapeHTML(matchedTerms)}
                    </div>
                ` : ""}
            </article>
        `;
    }).join("");
}

function renderQnaConversation() {
    if (qnaConversation.length === 0) {
        elements.qnaAnswer.innerHTML = `
            <p class="empty-state">
                Ask a question to understand the terms of your contract.
            </p>
        `;
        elements.qnaCitations.innerHTML = "";
        return;
    }

    elements.qnaAnswer.innerHTML = qnaConversation.map((message, index) => {
        const citations = Array.isArray(message.citations)
            ? message.citations
            : [];

        return `
            <article class="qna-conversation-turn">
                <div class="qna-user-message">
                    <strong>Your question</strong>
                    <p>${escapeHTML(message.question)}</p>
                </div>

                <div class="qna-answer-card">
                    <h3>ClauseLens Answer ${index + 1}</h3>
                    <p>${escapeHTML(message.answer)}</p>
                </div>

                <div class="qna-message-citations">
                    <h4 class="qna-citations-heading">
                        Supporting contract evidence
                    </h4>

                    ${citations.length > 0
                ? citations.map((citation, citationIndex) => {
                    const location = [
                        citation.page ? `Page ${citation.page}` : "",
                        citation.section
                            ? `Section: ${citation.section}`
                            : ""
                    ].filter(Boolean).join(" Â· ");

                    return `
                                <article class="qna-citation-card">
                                    <strong>Evidence ${citationIndex + 1}</strong>
                                    <span class="qna-citation-location">
                                        ${escapeHTML(
                        location || "Location unavailable"
                    )}
                                    </span>
                                    <blockquote>
                                        ${escapeHTML(citation.quote)}
                                    </blockquote>
                                </article>
                            `;
                }).join("")
                : `
                            <p class="empty-state">
                                No verified quotations are available
                                for this answer.
                            </p>
                        `
            }
                </div>
            </article>
        `;
    }).join("");

    elements.qnaCitations.innerHTML = "";

    elements.qnaAnswer.scrollTop = elements.qnaAnswer.scrollHeight;
}


async function askCurrentContract(question) {
    if (!latestAnalysisData || !latestAnalysisData.analysis_id) {
        elements.qnaStatus.textContent =
            "Please analyze a contract before asking questions.";
        return;
    }

    const analysisId = latestAnalysisData.analysis_id;

    // Reset history if the analyzed contract has changed.
    if (qnaConversationAnalysisId !== analysisId) {
        qnaConversation = [];
        qnaConversationAnalysisId = analysisId;
        renderQnaConversation();
    }

    const originalText = elements.qnaButton.textContent;

    elements.qnaButton.disabled = true;
    elements.qnaClearButton.disabled = true;
    elements.qnaButton.textContent = "Thinking...";
    elements.qnaStatus.textContent =
        "Reviewing relevant contract evidence...";

    // Convert previous turns into the backend's expected format.
    const history = qnaConversation.flatMap(message => [
        {
            role: "user",
            content: message.question
        },
        {
            role: "assistant",
            content: message.answer
        }
    ]).slice(-10);

    try {
        const response = await apiFetch(
            `${API_BASE}/api/analyses/${analysisId}/ask`,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },body: JSON.stringify({
                    analysis_id: latestAnalysisData.analysis_id
                })
                ({
                    question,
                    history
                })
            }
        );

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
            throw new Error(
                data.detail || "Unable to answer your question."
            );
        }

        // Save the successful exchange.
        qnaConversation.push({
            question,
            answer: data.answer,
            citations: data.citations || [],
            evidence_count: data.evidence_count || 0
        });

        renderQnaConversation();

        elements.qnaQuestion.value = "";

        elements.qnaStatus.textContent =
            `Answer generated using ${data.evidence_count} relevant contract passage(s).`;

    } catch (error) {
        elements.qnaStatus.textContent = error.message;

    } finally {
        elements.qnaButton.disabled = false;
        elements.qnaClearButton.disabled = false;
        elements.qnaButton.textContent = originalText;
    }
}

async function searchCurrentContract(query) {
    if (!latestAnalysisData || !latestAnalysisData.analysis_id) {
        elements.searchStatus.textContent =
            "Please analyze a contract before searching.";
        return;
    }

    const analysisId = latestAnalysisData.analysis_id;
    const originalText = elements.searchButton.textContent;

    elements.searchButton.disabled = true;
    elements.searchButton.textContent = "Searching...";
    elements.searchStatus.textContent = "Searching contract evidence...";

    elements.searchResults.innerHTML = `
        <p class="empty-state">Retrieving relevant clauses...</p>
    `;

    try {
        const params = new URLSearchParams({
            q: query,
            limit: "5"
        });

        const response = await apiFetch(
            `${API_BASE}/api/analyses/${analysisId}/search?${params}`
        );

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
            throw new Error(data.detail || "Contract search failed.");
        }

        renderSearchResults(data.results);

        elements.searchStatus.textContent =
            `${data.result_count} matching result${data.result_count === 1 ? "" : "s"} found.`;

    } catch (error) {
        elements.searchStatus.textContent = error.message;
        elements.searchResults.innerHTML = "";
    } finally {
        elements.searchButton.disabled = false;
        elements.searchButton.textContent = originalText;
    }
}


elements.form.addEventListener("submit", async event => {
    event.preventDefault();
    clearError();

    if (!selectedFile) {
        showError("Please select a contract file before starting the analysis.");
        return;
    }

    const formData = new FormData();
    formData.append("file", selectedFile);

    setLoading(true);
    elements.results.classList.add("hidden");
    elements.results.classList.remove("visible");

    try {
        const response = await apiFetch(`${API_BASE}/api/analyze`, {
            method: "POST",
            body: formData
        });

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
            const detail = typeof data.detail === "string"
                ? data.detail
                : "The server could not analyze this contract.";

            throw new Error(detail);
        }

        latestAnalysisData = data;
        loadContractLibrary();

        qnaConversation = [];
        qnaConversationAnalysisId = data.analysis_id;

        renderQnaConversation();

        elements.qnaStatus.textContent = "";

        renderResults(data);

    } catch (error) {
        showError(
            `${error.message}. Check that the FastAPI server is running and reachable.`
        );
    } finally {
        setLoading(false);
    }
});
elements.qnaForm.addEventListener("submit", event => {
    event.preventDefault();

    const question = elements.qnaQuestion.value.trim();

    if (!question) {
        elements.qnaStatus.textContent =
            "Please enter a question.";
        return;
    }

    askCurrentContract(question);
});
elements.qnaClearButton.addEventListener("click", () => {
    qnaConversation = [];
    qnaConversationAnalysisId = latestAnalysisData
        ? latestAnalysisData.analysis_id
        : null;

    renderQnaConversation();

    elements.qnaStatus.textContent =
        "Conversation cleared.";

    elements.qnaQuestion.value = "";
});


document.getElementById("new-analysis-button").addEventListener("click", () => {
    selectedFile = null;
    elements.file.value = "";
    elements.fileInfo.textContent = "No file selected";
    elements.results.classList.add("hidden");
    clearError();

    document.getElementById("upload-section").scrollIntoView({
        behavior: "smooth"
    });
});

elements.searchForm.addEventListener("submit", event => {
    event.preventDefault();

    const query = elements.searchQuery.value.trim();

    if (!query) {
        elements.searchStatus.textContent =
            "Please enter a search term.";
        return;
    }

    searchCurrentContract(query);
});

// Reference-workspace toolbar actions.
document.querySelectorAll(".tool-dock button").forEach(button => {
    button.addEventListener("click", () => {
        const action = button.dataset.action;
        if (action === "upload") {
            document.getElementById("upload-section").scrollIntoView({ behavior: "smooth", block: "center" });
            document.getElementById("contract-file").click();
        } else if (action === "constellation") {
            document.querySelector(".left-rail").scrollIntoView({ behavior: "smooth", block: "center" });
        } else if (action === "search") {
            document.getElementById("search-panel").scrollIntoView({ behavior: "smooth", block: "center" });
            document.getElementById("search-query").focus();
        } else if (action === "qna") {
            document.getElementById("qna-panel").scrollIntoView({ behavior: "smooth", block: "center" });
            document.getElementById("qna-question").focus();
        } else if (action === "pdf") {
            document.getElementById("download-pdf-button").click();
        } else if (action === "focus") {
            document.body.classList.toggle("focus-mode");
            showToast(document.body.classList.contains("focus-mode") ? "Focus mode enabled" : "Focus mode disabled");
        } else if (action === "command") {
            openCommandPalette();
        }
    });
});
document.querySelectorAll("[data-target]").forEach(button => {
    button.addEventListener("click", () => {
        const target = document.getElementById(button.dataset.target);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
    });
});
document.getElementById("focus-evidence").addEventListener("click", () => {
    document.getElementById("findings-list").scrollIntoView({ behavior: "smooth", block: "center" });
});
document.getElementById("graph-expand").addEventListener("click", () => {
    document.querySelector(".constellation-card").classList.toggle("graph-expanded");
});
// Reset the constellation graph without removing current analysis data.
function resetConstellation() {
    const svg = document.getElementById("constellation-graph");
    const graphCard = document.querySelector(".constellation-card");

    if (!svg) {
        showToast("Graph not found.");
        return;
    }

    // Restore the default graph dimensions.
    svg.setAttribute("viewBox", "0 0 300 390");
    svg.removeAttribute("style");

    // Return the graph card to its normal size.
    if (graphCard) {
        graphCard.classList.remove("graph-expanded");
    }

    // Bring the graph into view.
    svg.scrollIntoView({
        behavior: "smooth",
        block: "center"
    });

    showToast("Constellation view reset");
}

// Register Graph Reset only once.
document.getElementById("graph-reset")
    .addEventListener("click", resetConstellation);
function showToast(message) {
    const toast = document.getElementById("toast");
    toast.textContent = message;
    toast.classList.add("visible");
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(() => toast.classList.remove("visible"), 2400);
}
async function loadPortfolioStats() {
    const status = document.getElementById("portfolio-status");

    try {
        const response = await apiFetch(`${API_BASE}/api/dashboard/stats`);

        if (!response.ok) {
            throw new Error("Unable to load portfolio statistics.");
        }

        const stats = await response.json();

        document.getElementById("portfolio-documents").textContent =
            stats.total_documents ?? 0;

        document.getElementById("portfolio-analyses").textContent =
            stats.total_analyses ?? 0;

        document.getElementById("portfolio-high").textContent =
            stats.high_flags ?? 0;

        document.getElementById("portfolio-medium").textContent =
            stats.medium_flags ?? 0;

        document.getElementById("portfolio-low").textContent =
            stats.low_flags ?? 0;

        document.getElementById("portfolio-total").textContent =
            stats.total_flags ?? 0;

        status.textContent = "LIVE DATABASE";

    } catch (error) {
        status.textContent = "STATISTICS UNAVAILABLE";
        console.error("Portfolio statistics:", error);
    }
}
// Contract Library event handlers

document.getElementById("refresh-library")
    .addEventListener("click", async () => {
        await loadContractLibrary(
            document.getElementById("library-search").value
        );

        await loadPortfolioStats();
    });

document.getElementById("library-search")
    .addEventListener("input", event => {
        loadContractLibrary(event.target.value);
    });
// Handle Contract Library actions using event delegation.
document.getElementById("library-list")
    .addEventListener("click", async event => {
        const openButton = event.target.closest(".open-analysis");
        const deleteButton = event.target.closest(".delete-analysis");

        if (openButton) {
            const analysisId = Number(openButton.dataset.id);

            if (Number.isInteger(analysisId) && analysisId > 0) {
                await openSavedAnalysis(analysisId);
            }

            return;
        }

        if (deleteButton) {
            const analysisId = Number(deleteButton.dataset.id);

            if (Number.isInteger(analysisId) && analysisId > 0) {
                await deleteSavedAnalysis(analysisId);
                await loadPortfolioStats();
            }
        }
    });
// Load saved contracts and portfolio statistics.
loadContractLibrary();
loadPortfolioStats();
document.getElementById("download-pdf-button")
    .addEventListener("click", event => {
        downloadReport("pdf", event.currentTarget);
    });

document.getElementById("download-docx-button")
    .addEventListener("click", event => {
        downloadReport("docx", event.currentTarget);
    });

checkAPI();
