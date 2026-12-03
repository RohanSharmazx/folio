# Editorial Streaming UI & Live Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign the AI Research Agent web UI into a Warm Editorial Paper workspace (with Dark Obsidian toggle) backed by live SSE node streaming from FastAPI.

**Architecture:** `main.py` exposes `POST /research/stream` using FastAPI `StreamingResponse` over `research_graph.stream(..., stream_mode="updates")`, keeping `POST /research` intact as a JSON fallback. `templates/index.html` and `static/css/style.css` implement a prompt-first idle layout that transitions into a 4-stage pipeline strip and two-column Research Desk, driven by a chunked `fetch` SSE parser in `static/js/script.js` with zero frontend build tooling.

**Tech Stack:** Python 3.12+/FastAPI, LangGraph (`stream_mode="updates"`), Jinja2, vanilla HTML5/CSS3/ES2022, `marked.min.js`, Node.js (`node --test` / `node --check`), Python `unittest`.

**Spec:** [docs/superpowers/specs/2026-12-03-editorial-streaming-ui-design.md](../specs/2026-12-03-editorial-streaming-ui-design.md)

## Global Constraints

- Deploy cleanly on Vercel `@vercel/python` via `api/index.py` → `main.py` with `vercel.json` unchanged.
- Keep `graph.py`, `state.py`, `config.py` (`MAX_ITERATIONS = 3`), and `POST /research` JSON contract (`{"report": str, "sources": [{"title": str, "url": str}]}`) intact.
- Zero frontend build step (pure Jinja2 + vanilla HTML/CSS/JS).
- Never leak raw Python stack traces to the browser on stream errors.
- Default theme is Warm Editorial Paper (`data-theme="light"`, `#FAF8F5` canvas, `#14532D` accent); Dark Obsidian (`data-theme="dark"`, `#0B0D10` canvas, `#10B981` accent) via Light/Dark toggle persisted in `localStorage`.
- Craft rules: no `transition: all`, use `tabular-nums` on iteration counters and relevance scores, `text-wrap: balance` on headings, minimum `40px` hit areas on interactive buttons/chips, and `@media (prefers-reduced-motion: reduce)`.

## Review Focus

- **Blank/whitespace question submitted to `POST /research/stream`** → backend rejects with HTTP `400`, and frontend validates before/on submit without entering a stuck loading state.
- **Multi-iteration loop (`evaluator` sets `needs_more_research: true` up to `MAX_ITERATIONS = 3`)** → backend increments `iteration` cleanly and frontend resets node active states for the next cycle while updating sources and report without duplicating DOM panels.
- **Malformed/empty `url` or `score: None` in `SearchResult`** → backend preserves `None`/string safely and frontend `formatHostname` / `formatScore` never throw `TypeError` on `new URL(...)` or `.toFixed(2)`.
- **Unhandled exception mid-stream in `research_graph.stream(...)`** → backend logs traceback server-side and emits `event: error` with generic safe message; frontend exits loading state, preserves the user's question, and shows `#error-banner`.
- **`marked` CDN fails to load or SSE frames split mid-line across network chunks** → client SSE parser buffers incomplete lines across chunks and `renderMarkdown` falls back to escaped `<pre>`/paragraphs when `window.marked` is missing.

---

### Task 1: Backend SSE Streaming Endpoint & Gitignore Cleanup

**Files:**
- Modify: `main.py`
- Modify: `.gitignore`
- Test: `tests/test_research_stream.py`

**Interfaces:**
- Consumes: `graph.research_graph.stream(inputs, stream_mode="updates")`, `config.MAX_ITERATIONS`
- Produces:
  - `iter_research_sse(question: str, graph=research_graph, max_iterations: int = MAX_ITERATIONS) -> Iterator[str]` emitting SSE frames:
    - `event: step` with JSON `{"node": "planner", "iteration": int, "max_iterations": int, "search_query": str}`
    - `event: step` with JSON `{"node": "search", "iteration": int, "sources": [{"title": str, "url": str, "score": float | None}]}`
    - `event: step` with JSON `{"node": "writer", "iteration": int, "report": str}`
    - `event: step` with JSON `{"node": "evaluator", "iteration": int, "needs_more_research": bool, "feedback": str}`
    - `event: done` with JSON `{"report": str, "sources": list[dict], "iterations": int}`
    - `event: error` with JSON `{"message": "Research failed on server. Please try again."}`
  - Route `POST /research/stream` returning HTTP `400` (`JSONResponse` or `HTTPException`) on blank `question.strip()`, otherwise `StreamingResponse(..., media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_research_stream.py` with stubbed `fastapi`, `fastapi.responses`, `fastapi.staticfiles`, `fastapi.templating`, `pydantic`, `graph`, and `config` (matching `tests/test_content_extraction.py` pattern), testing:
- `test_sse_streams_multi_iteration_steps_and_done`: fake graph yields two iterations (`planner`, `search`, `writer`, `evaluator` with `needs_more_research=True`, then `planner`, `search`, `writer`, `evaluator` with `needs_more_research=False`); asserts emitted `event: step` payloads, incremented `iteration` (`1` then `2`), `score` preserved (`0.94` and `None`), and final `event: done` payload.
- `test_sse_emits_safe_error_on_exception`: fake graph raises `RuntimeError("secret key xyz")` mid-stream; asserts emitted `event: error` JSON has `"Research failed on server. Please try again."` and does NOT contain `"secret key xyz"` or `"Traceback"`.
- `test_research_stream_rejects_blank_question`: calls `asyncio.run(main.research_stream(ResearchRequest(question="   ")))`; asserts HTTP `400` (`HTTPException` status_code `400` or `JSONResponse` status_code `400`).

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest discover -s tests -v`
Expected: FAIL (`AttributeError: module 'main' has no attribute 'iter_research_sse'`)

- [ ] **Step 3: Implement `iter_research_sse` and `POST /research/stream` in `main.py`, and add `.superpowers/` to `.gitignore`**

In `main.py`:
- Extract `_initial_state(question: str) -> dict` shared by `research()` and `iter_research_sse()`.
- Implement `format_sse(event: str, payload: dict) -> str` returning `f"event: {event}\ndata: {json.dumps(payload)}\n\n"`.
- Implement `iter_research_sse(question: str, graph=research_graph, max_iterations: int = MAX_ITERATIONS)` iterating `graph.stream(_initial_state(question), stream_mode="updates")`, updating `iteration`, `latest_sources`, `latest_report`, catching `Exception` with `traceback.print_exc()` and yielding `format_sse("error", {"message": "Research failed on server. Please try again."})`.
- Add `@app.post("/research/stream")` validating `question = data.question.strip()` (raising `HTTPException(status_code=400, detail="Question must not be empty.")` when empty) and returning `StreamingResponse(iter_research_sse(question), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})`.
- Append `.superpowers/` to `.gitignore`.

- [ ] **Step 4: Run tests and syntax check**

Run: `python3 -m unittest discover -s tests -v && python3 -m py_compile main.py`
Expected: All tests in `tests/` PASS, `py_compile` exits `0`.

- [ ] **Step 5: Commit**

```bash
git add main.py .gitignore tests/test_research_stream.py
git commit -m "feat(api): add SSE streaming research endpoint"
```

---

### Task 2: Editorial HTML Structure & Warm Paper / Dark Obsidian CSS

**Files:**
- Modify: `templates/index.html`
- Modify: `static/css/style.css`
- Test: `tests/test_ui_structure.py`

**Interfaces:**
- Consumes: `/static/css/style.css`, `/static/js/script.js`, `https://cdn.jsdelivr.net/npm/marked/marked.min.js`
- Produces DOM contract for Task 3 (`static/js/script.js`):
  - Root theme attribute on `<html>`: `data-theme="light"` (default) or `"dark"`
  - `body` class `is-idle` on initial load (removed once a search starts)
  - `#theme-toggle` button (`aria-label`, 40px+ hit area)
  - `#question` textarea, `#research-btn` submit button, `.starter-chip` buttons with `data-question="..."` (3 starter prompts)
  - `#workspace` (`hidden` on initial load) containing:
    - `#error-banner` (`hidden` by default, `role="alert"`)
    - `#pipeline-strip` with `#iteration-badge` and step nodes `[data-step="planner"]`, `[data-step="search"]`, `[data-step="writer"]`, `[data-step="evaluator"]` (each has `.step-status` text node)
    - `#report-panel` with `#copy-report-btn` and `#report-content`
    - `#trace-panel` with `#trace-query`, `#trace-feedback`, and `#sources-list`

- [ ] **Step 1: Write the failing test**

Create `tests/test_ui_structure.py` verifying:
- `templates/index.html` contains all required IDs (`theme-toggle`, `question`, `research-btn`, `workspace`, `error-banner`, `pipeline-strip`, `iteration-badge`, `copy-report-btn`, `report-content`, `trace-query`, `trace-feedback`, `sources-list`), all 4 `data-step` values, 3 `.starter-chip` buttons with `data-question`, `hidden` on `#workspace` and `#error-banner`, and `is-idle` on `<body>`.
- `static/css/style.css` defines `#FAF8F5`, `#14532D`, `#0B0D10`, `#10B981`, `[data-theme="dark"]`, `tabular-nums`, `text-wrap: balance`, `@media (prefers-reduced-motion: reduce)`, `@media (max-width: 860px)`, and does NOT contain `transition: all`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests.test_ui_structure -v`
Expected: FAIL (missing new IDs/tokens in current `templates/index.html` and `static/css/style.css`)

- [ ] **Step 3: Rebuild `templates/index.html` and `static/css/style.css`**

- In `templates/index.html`:
  - Add tiny inline `<script>` in `<head>` reading `localStorage.getItem("research-agent-theme")` and setting `document.documentElement.dataset.theme` to `"dark"` or `"light"` (default `"light"`) before first paint.
  - Load `Newsreader`, `Plus Jakarta Sans`, and `JetBrains Mono` from Google Fonts with `display=swap`.
  - Build semantic masthead (title + subtitle + `#theme-toggle`), prompt composer (`#question` + `#research-btn` + `Cmd/Ctrl+Enter` hint + 3 `.starter-chip` buttons), and `#workspace` (`hidden`) with `#error-banner`, `#pipeline-strip`, `#report-panel`, and `#trace-panel`.
- In `static/css/style.css`:
  - Implement Warm Editorial Paper tokens on `:root` / `[data-theme="light"]` and Dark Obsidian tokens on `[data-theme="dark"]`.
  - Implement `body.is-idle` centered layout transitioning to top-docked header + 2-column `.desk-grid` (`minmax(0, 1.55fr) minmax(280px, 1fr)`, single column at `<= 860px`).
  - Style pipeline steps (`is-idle`, `is-active`, `is-done`, `is-refining`), markdown prose (`Newsreader` headings, code blocks, tables, blockquotes), source cards, concentric radii, explicit `transition-property`, `40px+` hit areas, and `@media (prefers-reduced-motion: reduce)`.

- [ ] **Step 4: Run tests to verify pass**

Run: `python3 -m unittest discover -s tests -v`
Expected: All Python tests PASS.

- [ ] **Step 5: Commit**

```bash
git add templates/index.html static/css/style.css tests/test_ui_structure.py
git commit -m "feat(ui): add editorial paper and obsidian themes with pipeline layout"
```

---

### Task 3: Client SSE Stream Handler, Live Pipeline Updates & Craft Interactions

**Files:**
- Modify: `static/js/script.js`
- Test: `tests/test_script_sse.mjs`

**Interfaces:**
- Consumes: Task 1 `POST /research/stream` SSE contract (`step`, `done`, `error`) and Task 2 DOM IDs/classes.
- Produces pure testable helpers (exported via `if (typeof module !== "undefined") module.exports = { ... }` for Node tests while running directly in browsers):
  - `parseSseChunk(buffer: string) -> { events: Array<{event: string, data: object}>, remainder: string }`
  - `formatHostname(rawUrl: string) -> string`
  - `formatScore(score: number | null | undefined) -> string`
  - `renderMarkdown(markdownText: string, markedLib: object | undefined) -> string` (escapes HTML and wraps paragraphs when `markedLib` is missing)

- [ ] **Step 1: Write the failing Node test**

Create `tests/test_script_sse.mjs` using `node:test` and `node:assert/strict` testing:
- `test_parseSseChunk_handles_split_chunks`: feeds an SSE stream split mid-JSON across two chunks; asserts `remainder` holds the partial line and second chunk yields complete `{event, data}` objects.
- `test_formatHostname_and_formatScore_handle_bad_inputs`: `formatHostname("https://www.nature.com/articles/1")` → `"nature.com"`, `formatHostname("not-a-url")` → `"not-a-url"`, `formatHostname("")` → `"Source"`, `formatScore(0.9412)` → `"0.94"`, `formatScore(null)` → `"—"`.
- `test_renderMarkdown_falls_back_safely_without_marked`: `renderMarkdown("<script>alert(1)</script>\n\nHello", undefined)` returns escaped HTML without `<script>` tags.

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test tests/test_script_sse.mjs`
Expected: FAIL (helpers not exported / defined in `static/js/script.js`)

- [ ] **Step 3: Implement `static/js/script.js`**

- Guard DOM wiring behind `if (typeof document !== "undefined")` so importing in Node only loads pure helpers.
- Implement `parseSseChunk`, `formatHostname`, `formatScore`, `renderMarkdown`, and `escapeHtml`.
- Wire:
  - Theme toggle updating `document.documentElement.dataset.theme` and `localStorage.setItem("research-agent-theme", ...)`.
  - Starter chip clicks populating `#question` and triggering search.
  - `Cmd/Ctrl+Enter` keydown on `#question` triggering search.
  - Submit flow: validate non-empty trimmed question (showing `#error-banner` if blank), remove `is-idle`, reveal `#workspace`, reset pipeline/trace/report/error state, abort any prior `AbortController`, stream `POST /research/stream` via `response.body.getReader()` + `TextDecoder`, apply `step` (`planner`, `search`, `writer`, `evaluator`), `done`, and `error` events incrementally, and support **Copy Markdown** from raw `latestReportMarkdown`.

- [ ] **Step 4: Run all tests and syntax checks**

Run: `node --check static/js/script.js && node --test tests/test_script_sse.mjs && python3 -m unittest discover -s tests -v`
Expected: `node --check` exits `0`, all 3 Node tests PASS, all Python tests PASS.

- [ ] **Step 5: Commit**

```bash
git add static/js/script.js tests/test_script_sse.mjs
git commit -m "feat(ui): stream live agent progress and add editorial interactions"
```
