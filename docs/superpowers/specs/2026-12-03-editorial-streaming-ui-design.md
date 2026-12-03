# Editorial Streaming UI & Live Pipeline Design

## Intent & Why

Replace the current static, single-column dark-blue form (`templates/index.html`, `static/css/style.css`, `static/js/script.js`) with an editorial research workspace that reflects how the multi-agent backend actually works. Instead of hiding `Planner → Search → Writer → Evaluator` behind a generic spinner and showing empty Report/Sources boxes on load, the UI starts clean and prompt-first, then streams each agent step live into a two-column reading desk.

## Goals, Non-Goals, Anti-Goals

### Goals
- **Warm Editorial Paper default theme** (`#FAF8F5` paper canvas, `#14532D` forest accent, serif report headings + crisp sans body) with an accessible **Light/Dark toggle** switching to **Dark Obsidian** (`#0B0D10` canvas, `#10B981` emerald accent), persisted in `localStorage`.
- **Prompt-first idle state:** Hide empty Report and Sources panels on initial load; provide 3 clickable starter prompts and `Cmd/Ctrl+Enter` submission.
- **Live 4-stage pipeline strip:** Stream `Planner`, `Search`, `Writer`, and `Evaluator` updates from FastAPI via SSE (`POST /research/stream`) as each LangGraph node finishes, including iteration count (`Iter 1/3`).
- **Two-column Research Desk:** Left column renders the Markdown report with a **Copy Markdown** action; right column displays the **Sources & Agent Trace** panel (Tavily titles, domain labels, relevance scores, search query used, and Evaluator feedback).
- **Zero frontend build step:** Keep pure Jinja2 + vanilla HTML/CSS/JS compatible with the existing `@vercel/python` deployment.

### Non-Goals
- User accounts, authentication, or server-side session/history database.
- Migrating the frontend to React, Next.js, or Tailwind.
- Token-by-token LLM word streaming (node-level updates via `stream_mode="updates"` are sufficient and avoid partial-markdown jitter).

### Anti-Goals
- Generic dark-slate SaaS card aesthetics (`#0f172a` / `#2563eb` defaults) or empty placeholder cards before a query runs.
- Breaking `POST /research` or leaking raw Python stack traces to the browser on server errors.

## Constraints

- **Deployment:** Must deploy cleanly on Vercel `@vercel/python` via `api/index.py` → `main.py` with `vercel.json` unchanged.
- **Backend compatibility:** Existing `graph.py` (`research_graph`), `state.py` (`AgentState`, `SearchResult`), `config.py` (`MAX_ITERATIONS = 3`), and `POST /research` JSON contract must remain intact.
- **CDN resilience:** Google Fonts and `marked.min.js` are loaded over HTTPS; typography must gracefully fall back to system serif/sans/mono fonts, and JS must escape plain text if `marked` fails to load.

## Architecture & Decisions

### 1. Backend SSE Endpoint (`main.py`)

Add `POST /research/stream` accepting `ResearchRequest` (`question: str`, stripped and rejected with HTTP `400` if empty).

- Uses `StreamingResponse` with `media_type="text/event-stream"` and headers `Cache-Control: no-cache`, `X-Accel-Buffering: no`.
- Calls `research_graph.stream(initial_state, stream_mode="updates")` inside a synchronous generator (executed off the event loop by FastAPI/Starlette).
- Tracks `iteration`, latest `report`, and latest `sources` across updates and emits SSE frames (`event: <name>\ndata: <json>\n\n`):
  - `event: step` on `planner`: `{"node": "planner", "iteration": N, "max_iterations": MAX_ITERATIONS, "search_query": str}`
  - `event: step` on `search`: `{"node": "search", "iteration": N, "sources": [{"title": str, "url": str, "score": float | None}]}`
  - `event: step` on `writer`: `{"node": "writer", "iteration": N, "report": str}`
  - `event: step` on `evaluator`: `{"node": "evaluator", "iteration": N, "needs_more_research": bool, "feedback": str}`
  - `event: done`: `{"report": str, "sources": list, "iterations": N}`
  - `event: error` (on exception inside the stream): logs traceback server-side and emits `{"message": "Research failed on server. Please try again."}` without exposing raw internals.
- Keep `POST /research` working as a non-streaming fallback. (Builder's call whether to also strip-validate empty `question` on `/research` or leave as-is.)

### 2. Frontend Structure & Visual System (`templates/index.html`, `static/css/style.css`)

- **Theme tokens via CSS custom properties** on `:root` (`data-theme="light"` default, `data-theme="dark"` override):
  - Light (`Warm Editorial Paper`): `--bg: #FAF8F5`, `--surface: #FFFFFF`, `--surface-muted: #F3EFE8`, `--border: #E5E0D8`, `--text: #1C1917`, `--text-muted: #57534E`, `--accent: #14532D`, `--accent-ink: #FAF8F5`, `--warn: #B45309`.
  - Dark (`Dark Obsidian`): `--bg: #0B0D10`, `--surface: #111318`, `--surface-muted: #161920`, `--border: #262A33`, `--text: #ECEEF2`, `--text-muted: #A1A1AA`, `--accent: #10B981`, `--accent-ink: #052E16`, `--warn: #F59E0B`.
- **Typography:** Load `Newsreader` (editorial serif for page title and report headings), `Plus Jakarta Sans` (UI & body), and `JetBrains Mono` (queries, scores, iteration pills), with system fallbacks. Apply `font-variant-numeric: tabular-nums` to iteration counters and relevance scores, and `text-wrap: balance` to headings.
- **Craft details:** Concentric border radii across outer workspace cards and inner chips/source items; explicit `transition-property` (no `transition: all`); minimum `40px–44px` hit areas on buttons, theme toggle, and starter chips; `@media (prefers-reduced-motion: reduce)` disables pulse/entrance animations.
- **Responsive layout:**
  - Idle state (`body.is-idle`): Centered masthead + prompt composer + 3 starter chips; `#workspace` hidden.
  - Active/Results state: Header/composer docks cleanly at top; `#workspace` reveals the 4-node Pipeline Strip (`Planner`, `Search`, `Writer`, `Evaluator` + `Iter X/3` pill) and a 2-column grid (`minmax(0, 1.55fr) minmax(280px, 1fr)`), collapsing to 1 column under `860px`.

### 3. Client Streaming & Interactions (`static/js/script.js`)

- **Theme initialization:** Read `localStorage.getItem("research-agent-theme")`, default to `"light"`, update `document.documentElement.dataset.theme`, and toggle label (`Dark mode` / `Light mode`).
- **SSE over `fetch`:** Use `fetch("/research/stream", { method: "POST", ... })` and parse `response.body.getReader()` line-by-line for `event:` and `data:` frames (because native `EventSource` only supports `GET`). Abort an in-flight request via `AbortController` if the user starts a new search or clicks Stop/Cancel (builder's call on adding a Cancel state on the submit button while running).
- **Incremental UI updates:**
  - `planner` step → marks `Planner` done, shows `search_query` in Trace, sets `Search` active.
  - `search` step → marks `Search (N)` done, renders scored source cards (hostname extracted via `new URL(url).hostname`, score formatted to 2 decimals) in Sources panel, sets `Writer` active.
  - `writer` step → marks `Writer` done, stores raw markdown in memory, renders `#report-content` via `marked.parse(report)`, enables **Copy Markdown**, sets `Evaluator` active.
  - `evaluator` step → marks `Evaluator` done, displays feedback/verdict in Trace; if `needs_more_research` is `true` and `iteration < max_iterations`, updates iteration pill and sets `Planner` active for the next cycle.
  - `done` / `error` → finalizes button state; on `error` (or non-OK HTTP), shows an inline alert banner without clearing the user's question.

## Left to the Builder

- Exact starter prompt copy (3 concise, diverse research questions).
- Whether to allow cancelling an in-flight stream (`AbortController`) from the button while researching.
- Exact CSS spacing, responsive breakpoints around `860px`, and copy-confirmation timeout (`~1.5–2s`).
- Unit tests for `POST /research/stream` SSE event formatting and error handling using mocked `research_graph.stream`.
