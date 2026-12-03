import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const {
    parseSseChunk,
    formatHostname,
    formatScore,
    renderMarkdown,
    resolveEvaluatorDisplay,
    haltStepState,
} = require("../static/js/script.js");

test("test_parseSseChunk_handles_split_chunks", () => {
    const chunk1 = 'event: step\ndata: {"node":"planner","iteration":1,"search_qu';
    const chunk2 = 'ery":"quantum computing"}\n\nevent: done\ndata: {"report":"ok","sources":[],"iterations":1}\n\n';

    const first = parseSseChunk(chunk1);
    assert.equal(first.events.length, 0);
    assert.equal(first.remainder, chunk1);

    const second = parseSseChunk(first.remainder + chunk2);
    assert.equal(second.remainder, "");
    assert.equal(second.events.length, 2);
    assert.deepEqual(second.events[0], {
        event: "step",
        data: { node: "planner", iteration: 1, search_query: "quantum computing" },
    });
    assert.deepEqual(second.events[1], {
        event: "done",
        data: { report: "ok", sources: [], iterations: 1 },
    });
});

test("test_formatHostname_and_formatScore_handle_bad_inputs", () => {
    assert.equal(formatHostname("https://www.nature.com/articles/1"), "nature.com");
    assert.equal(formatHostname("not-a-url"), "not-a-url");
    assert.equal(formatHostname(""), "Source");
    assert.equal(formatScore(0.9412), "0.94");
    assert.equal(formatScore(null), "—");
    assert.equal(formatScore(undefined), "—");
});

test("test_renderMarkdown_falls_back_safely_without_marked", () => {
    const html = renderMarkdown("<script>alert(1)</script>\n\nHello", undefined);
    assert.equal(html.includes("<script>"), false);
    assert.equal(html.includes("&lt;script&gt;alert(1)&lt;/script&gt;"), true);
    assert.equal(html.includes("Hello"), true);
});

test("test_resolveEvaluatorDisplay_handles_max_iterations_incomplete", () => {
    assert.deepEqual(resolveEvaluatorDisplay(true, 1, 3), { state: "active", statusText: "Refining..." });
    assert.deepEqual(resolveEvaluatorDisplay(true, 3, 3), { state: "done", statusText: "Max iterations" });
    assert.deepEqual(resolveEvaluatorDisplay(false, 2, 3), { state: "done", statusText: "Sufficient" });
});

test("test_haltStepState_stops_active_steps_only", () => {
    assert.deepEqual(haltStepState("active"), { state: "idle", statusText: "Stopped" });
    assert.deepEqual(haltStepState("done"), { state: "done", statusText: null });
    assert.deepEqual(haltStepState("idle"), { state: "idle", statusText: null });
});
