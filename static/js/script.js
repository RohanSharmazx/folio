function escapeHtml(text) {
    return String(text)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function parseSseChunk(buffer) {
    const normalized = String(buffer || "").replace(/\r\n/g, "\n");
    const blocks = normalized.split("\n\n");
    const remainder = blocks.pop() ?? "";
    const events = [];

    for (const block of blocks) {
        if (!block.trim()) continue;
        let eventName = "message";
        const dataLines = [];

        for (const line of block.split("\n")) {
            if (!line || line.startsWith(":")) continue;
            if (line.startsWith("event:")) {
                eventName = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
                dataLines.push(line.slice(5).trimStart());
            }
        }

        if (dataLines.length === 0) continue;
        try {
            const data = JSON.parse(dataLines.join("\n"));
            events.push({ event: eventName, data });
        } catch (_) {
            // Skip malformed JSON frames so subsequent frames still process.
        }
    }

    return { events, remainder };
}

function formatHostname(rawUrl) {
    const trimmed = String(rawUrl || "").trim();
    if (!trimmed) return "Source";
    try {
        return new URL(trimmed).hostname.replace(/^www\./, "") || trimmed;
    } catch (_) {
        return trimmed;
    }
}

function formatScore(score) {
    if (typeof score === "number" && Number.isFinite(score)) {
        return score.toFixed(2);
    }
    return "—";
}

function renderMarkdown(markdownText, markedLib) {
    const text = String(markdownText || "");
    if (markedLib && typeof markedLib.parse === "function") {
        return markedLib.parse(text);
    }
    return text
        .split(/\n{2,}/)
        .filter((part) => part.trim())
        .map((part) => `<p>${escapeHtml(part).replace(/\n/g, "<br>")}</p>`)
        .join("");
}

function isSafeHttpUrl(rawUrl) {
    return /^https?:\/\//i.test(String(rawUrl || "").trim());
}

function resolveEvaluatorDisplay(needsMoreResearch, iteration, maxIterations) {
    const needsMore = Boolean(needsMoreResearch);
    if (needsMore && iteration < maxIterations) {
        return { state: "active", statusText: "Refining..." };
    }
    return { state: "done", statusText: needsMore ? "Max iterations" : "Sufficient" };
}

function haltStepState(state) {
    if (state === "active") {
        return { state: "idle", statusText: "Stopped" };
    }
    return { state, statusText: null };
}

if (typeof document !== "undefined") {
    const THEME_KEY = "research-agent-theme";
    const questionInput = document.getElementById("question");
    const researchBtn = document.getElementById("research-btn");
    const themeToggle = document.getElementById("theme-toggle");
    const themeLabel = themeToggle?.querySelector(".theme-label");
    const staticPreview = document.documentElement.dataset.staticPreview === "true";
    const staticPreviewNotice = document.getElementById("static-preview-notice");
    const workspace = document.getElementById("workspace");
    const errorBanner = document.getElementById("error-banner");
    const iterationBadge = document.getElementById("iteration-badge");
    const copyReportBtn = document.getElementById("copy-report-btn");
    const reportContent = document.getElementById("report-content");
    const traceQuery = document.getElementById("trace-query");
    const traceFeedback = document.getElementById("trace-feedback");
    const sourcesList = document.getElementById("sources-list");
    const starterChips = document.querySelectorAll(".starter-chip");

    let activeController = null;
    let latestReportMarkdown = "";
    let copyTimer = null;

    function syncThemeUi(theme) {
        document.documentElement.dataset.theme = theme;
        if (themeLabel) {
            themeLabel.textContent = theme === "dark" ? "Light mode" : "Dark mode";
        }
    }

    syncThemeUi(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
    if (staticPreview && staticPreviewNotice) {
        staticPreviewNotice.hidden = false;
    }

    themeToggle?.addEventListener("click", () => {
        const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        syncThemeUi(next);
        try {
            localStorage.setItem(THEME_KEY, next);
        } catch (_) {}
    });

    function setStepState(stepName, state, statusText) {
        const el = document.querySelector(`.pipeline-step[data-step="${stepName}"]`);
        if (!el) return;
        el.dataset.state = state;
        const statusEl = el.querySelector(".step-status");
        if (statusEl && statusText !== undefined) {
            statusEl.textContent = statusText;
        }
    }

    function resetPipelineForIteration(iteration, maxIterations) {
        if (iterationBadge) {
            iterationBadge.textContent = `Iter ${iteration} / ${maxIterations}`;
        }
        setStepState("planner", "active", "Planning query...");
        setStepState("search", "idle", "Waiting");
        setStepState("writer", "idle", "Waiting");
        setStepState("evaluator", "idle", "Waiting");
    }

    function haltActiveSteps() {
        for (const el of document.querySelectorAll(".pipeline-step")) {
            const next = haltStepState(el.dataset.state);
            el.dataset.state = next.state;
            if (next.statusText !== null) {
                const statusEl = el.querySelector(".step-status");
                if (statusEl) statusEl.textContent = next.statusText;
            }
        }
    }

    function showError(message) {
        haltActiveSteps();
        if (!errorBanner) return;
        errorBanner.textContent = message;
        errorBanner.hidden = false;
    }

    function clearError() {
        if (!errorBanner) return;
        errorBanner.textContent = "";
        errorBanner.hidden = true;
    }

    function renderSources(sources) {
        if (!sourcesList) return;
        sourcesList.innerHTML = "";
        for (const source of sources || []) {
            const li = document.createElement("li");
            li.className = "source-card";

            const meta = document.createElement("div");
            meta.className = "source-meta";

            const host = document.createElement("span");
            host.textContent = formatHostname(source.url);

            const score = document.createElement("span");
            score.className = "source-score";
            score.textContent = formatScore(source.score);

            meta.appendChild(host);
            meta.appendChild(score);

            const link = document.createElement("a");
            link.className = "source-link";
            link.textContent = source.title || formatHostname(source.url);
            if (isSafeHttpUrl(source.url)) {
                link.href = source.url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
            } else {
                link.href = "#";
            }

            li.appendChild(meta);
            li.appendChild(link);
            sourcesList.appendChild(li);
        }
    }

    function applyStreamEvent(eventName, data, state) {
        if (eventName === "error") {
            state.sawError = true;
            showError(data?.message || "Something went wrong while generating the report.");
            return;
        }

        if (eventName === "done") {
            state.sawDone = true;
            if (typeof data?.report === "string" && data.report) {
                latestReportMarkdown = data.report;
                reportContent.innerHTML = renderMarkdown(data.report, window.marked);
                copyReportBtn.disabled = false;
            }
            if (Array.isArray(data?.sources)) {
                renderSources(data.sources);
            }
            return;
        }

        if (eventName !== "step" || !data) return;

        const maxIter = data.max_iterations || state.maxIterations;
        state.maxIterations = maxIter;
        const iter = data.iteration || state.iteration || 1;
        state.iteration = iter;
        if (iterationBadge) {
            iterationBadge.textContent = `Iter ${iter} / ${maxIter}`;
        }

        if (data.node === "planner") {
            if (iter > 1) {
                resetPipelineForIteration(iter, maxIter);
            }
            setStepState("planner", "done", "Query ready");
            setStepState("search", "active", "Searching web...");
            if (traceQuery) {
                traceQuery.textContent = data.search_query || "—";
            }
        } else if (data.node === "search") {
            const count = Array.isArray(data.sources) ? data.sources.length : 0;
            setStepState("search", "done", `${count} sources`);
            setStepState("writer", "active", "Drafting report...");
            renderSources(data.sources || []);
        } else if (data.node === "writer") {
            setStepState("writer", "done", "Draft ready");
            setStepState("evaluator", "active", "Reviewing...");
            if (typeof data.report === "string") {
                latestReportMarkdown = data.report;
                reportContent.innerHTML = renderMarkdown(data.report, window.marked);
                copyReportBtn.disabled = !data.report;
            }
        } else if (data.node === "evaluator") {
            const needsMore = Boolean(data.needs_more_research);
            if (traceFeedback) {
                traceFeedback.textContent = data.feedback || (needsMore ? "Needs more research" : "Sufficient");
            }
            const evalUi = resolveEvaluatorDisplay(needsMore, iter, maxIter);
            setStepState("evaluator", evalUi.state, evalUi.statusText);
            if (needsMore && iter < maxIter) {
                setStepState("planner", "active", "Re-planning...");
            }
        }
    }

    async function startResearch() {
        if (staticPreview) {
            showError("Live research requires the Python backend, which is not hosted on GitHub Pages.");
            return;
        }

        const question = questionInput.value.trim();
        if (!question) {
            showError("Please enter a research question before submitting.");
            questionInput.focus();
            return;
        }

        if (activeController) {
            activeController.abort();
        }
        const controller = new AbortController();
        activeController = controller;

        document.body.classList.remove("is-idle");
        workspace.hidden = false;
        clearError();
        resetPipelineForIteration(1, 3);
        latestReportMarkdown = "";
        reportContent.innerHTML = "";
        sourcesList.innerHTML = "";
        traceQuery.textContent = "—";
        traceFeedback.textContent = "—";
        copyReportBtn.disabled = true;
        researchBtn.disabled = true;
        researchBtn.textContent = "Researching...";

        const streamState = {
            iteration: 1,
            maxIterations: 3,
            sawDone: false,
            sawError: false,
        };

        try {
            const response = await fetch("/research/stream", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question }),
                signal: controller.signal,
            });

            if (!response.ok) {
                let message = `Request failed (${response.status}).`;
                try {
                    const errJson = await response.json();
                    if (errJson?.detail) message = errJson.detail;
                } catch (_) {}
                throw new Error(message);
            }

            if (!response.body) {
                throw new Error("Streaming is unavailable in this browser.");
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = "";

            while (true) {
                const { value, done } = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, { stream: true });
                const parsed = parseSseChunk(buffer);
                buffer = parsed.remainder;
                for (const item of parsed.events) {
                    applyStreamEvent(item.event, item.data, streamState);
                }
            }

            if (buffer.trim()) {
                const tail = parseSseChunk(buffer + "\n\n");
                for (const item of tail.events) {
                    applyStreamEvent(item.event, item.data, streamState);
                }
            }

            if (!streamState.sawDone && !streamState.sawError) {
                showError("Connection ended before the report finished.");
            }
        } catch (err) {
            if (err?.name === "AbortError") return;
            console.error(err);
            showError(err?.message || "Something went wrong while generating the report.");
        } finally {
            if (activeController === controller) {
                activeController = null;
                researchBtn.disabled = false;
                researchBtn.textContent = "Research";
            }
        }
    }

    researchBtn?.addEventListener("click", startResearch);

    questionInput?.addEventListener("keydown", (event) => {
        if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
            event.preventDefault();
            startResearch();
        }
    });

    for (const chip of starterChips) {
        chip.addEventListener("click", () => {
            questionInput.value = chip.dataset.question || "";
            startResearch();
        });
    }

    copyReportBtn?.addEventListener("click", async () => {
        if (!latestReportMarkdown) return;
        try {
            await navigator.clipboard.writeText(latestReportMarkdown);
            copyReportBtn.textContent = "Copied";
            if (copyTimer) clearTimeout(copyTimer);
            copyTimer = setTimeout(() => {
                copyReportBtn.textContent = "Copy Markdown";
            }, 1800);
        } catch (_) {
            showError("Unable to copy markdown to clipboard.");
        }
    });
}

if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        escapeHtml,
        parseSseChunk,
        formatHostname,
        formatScore,
        renderMarkdown,
        resolveEvaluatorDisplay,
        haltStepState,
    };
}
