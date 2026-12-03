import asyncio
import importlib
import json
import os
import sys
import types
import unittest
from unittest.mock import MagicMock


WORKTREE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _install_stubs():
    saved = {}
    mods = {}

    def put(name, mod):
        saved[name] = sys.modules.get(name)
        mods[name] = mod

    fastapi_mod = types.ModuleType("fastapi")

    class _FastAPI:
        def mount(self, *args, **kwargs):
            pass

        def get(self, *args, **kwargs):
            return lambda fn: fn

        def post(self, *args, **kwargs):
            return lambda fn: fn

    class _HTTPException(Exception):
        def __init__(self, status_code: int, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    fastapi_mod.FastAPI = _FastAPI
    fastapi_mod.Request = object
    fastapi_mod.HTTPException = _HTTPException
    put("fastapi", fastapi_mod)

    responses_mod = types.ModuleType("fastapi.responses")

    class _StreamingResponse:
        def __init__(self, content, media_type=None, headers=None):
            self.content = content
            self.media_type = media_type
            self.headers = headers or {}

    responses_mod.HTMLResponse = object
    responses_mod.StreamingResponse = _StreamingResponse
    put("fastapi.responses", responses_mod)

    staticfiles_mod = types.ModuleType("fastapi.staticfiles")
    staticfiles_mod.StaticFiles = lambda **kwargs: object()
    put("fastapi.staticfiles", staticfiles_mod)

    templating_mod = types.ModuleType("fastapi.templating")
    templating_mod.Jinja2Templates = lambda **kwargs: MagicMock()
    put("fastapi.templating", templating_mod)

    pydantic_mod = types.ModuleType("pydantic")

    class _BaseModel:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    pydantic_mod.BaseModel = _BaseModel
    put("pydantic", pydantic_mod)

    graph_mod = types.ModuleType("graph")
    graph_mod.research_graph = MagicMock()
    put("graph", graph_mod)

    cfg_mod = types.ModuleType("config")
    cfg_mod.MAX_ITERATIONS = 3
    put("config", cfg_mod)

    sys.modules.update(mods)
    return saved


def _parse_frames(chunks):
    parsed = []
    for frame in chunks:
        event_name = None
        data_line = None
        for line in frame.strip().splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: "):]
            elif line.startswith("data: "):
                data_line = json.loads(line[len("data: "):])
        parsed.append((event_name, data_line))
    return parsed


class ResearchStreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if WORKTREE_ROOT not in sys.path:
            sys.path.insert(0, WORKTREE_ROOT)
        cls._saved = _install_stubs()
        sys.modules.pop("main", None)
        cls.main = importlib.import_module("main")

    @classmethod
    def tearDownClass(cls):
        sys.modules.pop("main", None)
        for name, orig in cls._saved.items():
            if orig is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = orig

    def test_sse_streams_multi_iteration_steps_and_done(self):
        fake_graph = MagicMock()
        fake_graph.stream.return_value = iter([
            {"planner": {"search_query": "query one", "iteration_count": 1}},
            {"search": {"search_results": [{"title": "Doc 1", "url": "https://nature.com/1", "score": 0.94, "content": "x"}]}},
            {"writer": {"report": "Draft 1"}},
            {"evaluator": {"needs_more_research": True, "feedback": "Need benchmarks"}},
            {"planner": {"search_query": "query two", "iteration_count": 2}},
            {"search": {"search_results": [{"title": "Doc 2", "url": "https://mit.edu/2", "score": None, "content": "y"}]}},
            {"writer": {"report": "# Final Report"}},
            {"evaluator": {"needs_more_research": False, "feedback": "Complete"}},
        ])

        frames = _parse_frames(list(self.main.iter_research_sse("Quantum?", graph=fake_graph, max_iterations=3)))
        events = [name for name, _ in frames]
        self.assertEqual(events, ["step", "step", "step", "step", "step", "step", "step", "step", "done"])

        self.assertEqual(frames[0][1], {"node": "planner", "iteration": 1, "max_iterations": 3, "search_query": "query one"})
        self.assertEqual(frames[1][1]["sources"], [{"title": "Doc 1", "url": "https://nature.com/1", "score": 0.94}])
        self.assertEqual(frames[3][1], {"node": "evaluator", "iteration": 1, "needs_more_research": True, "feedback": "Need benchmarks"})
        self.assertEqual(frames[4][1]["iteration"], 2)
        self.assertEqual(frames[5][1]["sources"], [{"title": "Doc 2", "url": "https://mit.edu/2", "score": None}])
        self.assertEqual(
            frames[-1][1],
            {
                "report": "# Final Report",
                "sources": [{"title": "Doc 2", "url": "https://mit.edu/2", "score": None}],
                "iterations": 2,
            },
        )

    def test_sse_emits_safe_error_on_exception(self):
        def failing_stream(*args, **kwargs):
            yield {"planner": {"search_query": "q1", "iteration_count": 1}}
            raise RuntimeError("secret key xyz")

        fake_graph = MagicMock()
        fake_graph.stream.side_effect = failing_stream

        raw_chunks = list(self.main.iter_research_sse("Quantum?", graph=fake_graph, max_iterations=3))
        joined = "".join(raw_chunks)
        self.assertNotIn("secret key xyz", joined)
        self.assertNotIn("Traceback", joined)

        frames = _parse_frames(raw_chunks)
        self.assertEqual(frames[-1], ("error", {"message": "Research failed on server. Please try again."}))

    def test_research_stream_rejects_blank_question(self):
        req = self.main.ResearchRequest(question="   ")
        with self.assertRaises(self.main.HTTPException) as ctx:
            asyncio.run(self.main.research_stream(req))
        self.assertEqual(ctx.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
