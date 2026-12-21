import html
import unittest

from vitaforge.core.reports import render_markdown


class ReportPrivacyTests(unittest.TestCase):
    def test_attachment_derived_markup_is_rendered_as_text(self):
        marker = "![sample](https://example.invalid/sample.png)"
        result = {
            "kind": "source",
            "artifact": {"name": "`name`", "path": "/local/source"},
            "summary": marker,
            "blockers": [marker],
            "findings": [{"severity": "warning", "category": marker, "message": marker}],
            "capabilities": [{"level": "unknown", "name": marker, "detail": marker}],
            "details_text": "literal details\n`````\n" + marker,
            "limitations": ["<img src=x>"],
        }
        rendered = render_markdown(result)
        front, details = rendered.split("## Details\n", 1)
        self.assertNotIn("![", front)
        self.assertNotIn("https://", front)
        self.assertIn(marker, html.unescape(front))
        self.assertIn("``````text\nliteral details\n`````\n" + marker, details)
        self.assertNotIn("<img", rendered)
        self.assertIn("<img src=x>", html.unescape(rendered))
