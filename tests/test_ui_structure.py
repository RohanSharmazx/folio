from html.parser import HTMLParser
import os
import re
import unittest


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


class _DomCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.classes = set()
        self.body_classes = set()
        self.steps = set()
        self.starter_questions = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if "id" in attr_map:
            self.ids[attr_map["id"]] = (tag, attr_map)
        cls = attr_map.get("class", "")
        for part in cls.split():
            self.classes.add(part)
            if tag == "body":
                self.body_classes.add(part)
        if "data-step" in attr_map:
            self.steps.add(attr_map["data-step"])
        if "starter-chip" in cls.split() and "data-question" in attr_map:
            self.starter_questions.append(attr_map["data-question"])


class UiStructureTests(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8") as f:
            self.html = f.read()
        with open(os.path.join(ROOT, "static", "css", "style.css"), encoding="utf-8") as f:
            self.css = f.read()

    def test_html_contains_editorial_workspace_contract(self):
        parser = _DomCollector()
        parser.feed(self.html)

        required_ids = [
            "theme-toggle",
            "question",
            "research-btn",
            "workspace",
            "error-banner",
            "pipeline-strip",
            "iteration-badge",
            "copy-report-btn",
            "report-content",
            "trace-query",
            "trace-feedback",
            "sources-list",
        ]
        for elem_id in required_ids:
            self.assertIn(elem_id, parser.ids, f"Missing element #{elem_id}")

        self.assertIn("is-idle", parser.body_classes)
        self.assertIn("hidden", parser.ids["workspace"][1])
        self.assertIn("hidden", parser.ids["error-banner"][1])
        self.assertEqual(parser.ids["error-banner"][1].get("role"), "alert")
        self.assertEqual(parser.steps, {"planner", "search", "writer", "evaluator"})
        self.assertEqual(len(parser.starter_questions), 3)
        self.assertTrue(all(q.strip() for q in parser.starter_questions))

    def test_error_banner_is_outside_workspace(self):
        err_pos = self.html.index('id="error-banner"')
        ws_pos = self.html.index('id="workspace"')
        self.assertLess(err_pos, ws_pos)

    def test_css_defines_both_themes_and_craft_rules(self):
        for token in ["#FAF8F5", "#14532D", "#0B0D10", "#10B981", '[data-theme="dark"]', "tabular-nums", "text-wrap: balance"]:
            self.assertIn(token, self.css)
        self.assertRegex(self.css, r"@media\s*\(\s*prefers-reduced-motion:\s*reduce\s*\)")
        self.assertRegex(self.css, r"@media\s*\(\s*max-width:\s*860px\s*\)")
        self.assertNotRegex(self.css, r"transition\s*:\s*all\b")


if __name__ == "__main__":
    unittest.main()
