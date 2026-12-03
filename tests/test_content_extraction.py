import importlib
import sys
import types
import unittest
from unittest.mock import MagicMock


def _stub_external_deps():
    """Stub third-party packages when running unit tests without a virtualenv."""
    stubs = {}
    if "langchain_core" not in sys.modules:
        lc_core = types.ModuleType("langchain_core")
        lc_messages = types.ModuleType("langchain_core.messages")

        class _Msg:
            def __init__(self, content=""):
                self.content = content

        lc_messages.BaseMessage = _Msg
        lc_messages.SystemMessage = _Msg
        lc_messages.HumanMessage = _Msg
        stubs["langchain_core"] = lc_core
        stubs["langchain_core.messages"] = lc_messages

    if "langgraph" not in sys.modules:
        lg = types.ModuleType("langgraph")
        lg_graph = types.ModuleType("langgraph.graph")
        lg_msg = types.ModuleType("langgraph.graph.message")
        lg_msg.add_messages = lambda a, b: a + b
        stubs["langgraph"] = lg
        stubs["langgraph.graph"] = lg_graph
        stubs["langgraph.graph.message"] = lg_msg

    if "pydantic" not in sys.modules:
        pyd = types.ModuleType("pydantic")

        class _BaseModel:
            pass

        pyd.BaseModel = _BaseModel
        stubs["pydantic"] = pyd

    if "config" not in sys.modules:
        cfg = types.ModuleType("config")
        cfg.llm = MagicMock()
        cfg.MAX_ITERATIONS = 3
        stubs["config"] = cfg

    sys.modules.update(stubs)
    return stubs


class ContentExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _stub_external_deps()
        cls.formatter = importlib.import_module("utils.formatter")
        cls.planner = importlib.import_module("nodes.planner")
        cls.writer = importlib.import_module("nodes.writer")

    def test_extract_text_handles_str_and_gemini_blocks(self):
        extract = self.formatter.extract_text
        self.assertEqual(extract("plain query"), "plain query")
        self.assertEqual(extract(None), "")
        self.assertEqual(extract([]), "")
        self.assertEqual(
            extract([
                {"type": "thinking", "thinking": "hidden"},
                {"type": "text", "text": "quantum computing limits", "extras": {"signature": "abc"}},
            ]),
            "quantum computing limits",
        )
        self.assertEqual(extract(["part1 ", {"text": "part2"}]), "part1 part2")

    def test_planner_node_normalizes_list_content_to_str(self):
        fake_llm = MagicMock()
        fake_llm.invoke.return_value = MagicMock(
            content=[{"type": "text", "text": "  quantum error correction  ", "extras": {"signature": "sig"}}]
        )
        self.planner.llm = fake_llm
        out = self.planner.planner_node({"question": "Why are quantum computers hard?", "iteration_count": 0})
        self.assertIsInstance(out["search_query"], str)
        self.assertEqual(out["search_query"], "quantum error correction")
        self.assertEqual(out["iteration_count"], 1)

    def test_writer_node_normalizes_list_content_to_str(self):
        fake_llm = MagicMock()
        fake_llm.invoke.return_value = MagicMock(
            content=[
                {"type": "thinking", "thinking": "drafting"},
                {"type": "text", "text": "# Report\n\nSummary."},
            ]
        )
        self.writer.llm = fake_llm
        out = self.writer.writer_node({"question": "Test?", "search_results": []})
        self.assertIsInstance(out["report"], str)
        self.assertEqual(out["report"], "# Report\n\nSummary.")


if __name__ == "__main__":
    unittest.main()
