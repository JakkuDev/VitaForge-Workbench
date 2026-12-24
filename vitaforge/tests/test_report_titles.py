import html
import unittest

from vitaforge.core.reports import render_markdown, render_text


class ReportTitleTests(unittest.TestCase):
    """Build and emulator reports carry their own title; inspections are named by kind."""

    def test_a_reports_title_is_kept_in_both_exports_and_escaped_in_markdown(self):
        title = "Emulator test [x](https://example.invalid) `a`"
        result = {"kind": "vpk", "title": title, "artifact": {"name": "game.vpk", "path": "game.vpk"}}
        heading = render_markdown(result).splitlines()[0]
        self.assertEqual(html.unescape(heading), f"# VitaForge inspection: {title}")
        for live in ("](", "https://", "`"):
            self.assertNotIn(live, heading)
        self.assertIn(f"Kind:       {title}\n", render_text(result))

    def test_without_a_title_the_kind_names_the_report(self):
        result = {"kind": "vpk", "artifact": {}}
        plain = render_text(result)
        self.assertIn(f"# VitaForge inspection: {plain.split('Kind:       ')[1].splitlines()[0]}",
                      html.unescape(render_markdown(result)))
