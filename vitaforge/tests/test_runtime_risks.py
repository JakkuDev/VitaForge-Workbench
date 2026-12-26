import tempfile
import unittest
from pathlib import Path

from vitaforge.core.inspections import run_inspection
from vitaforge.core.limits import Limits

RENDERER = "void init(void) { renderer = SDL_CreateRenderer(window, -1, 0); }\n"


class RuntimeRiskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def risks(self, **files):
        for name, text in files.items():
            (self.root / f"{name}.c").write_text(text, encoding="utf-8")
        result = run_inspection("source", self.root)
        self.assertEqual(result["status"], "complete", result)
        self.result = result
        return {risk["id"]: risk for risk in result["data"]["vita_runtime_risks"]}

    def test_each_call_rule_reports_its_line(self):
        found = self.risks(main=RENDERER + (
            "void draw(void) {\n"
            "  SDL_SetRenderTarget(renderer, label);\n"
            "  SDL_RenderReadPixels(renderer, 0, 0, pixels, 4);\n"
            "  SDL_StartTextInput();\n"
            "}\n"))
        self.assertEqual(found["render-targets"]["where"], ["main.c:3"])
        self.assertEqual(found["screen-readback"]["where"], ["main.c:4"])
        self.assertEqual(found["text-input"]["where"], ["main.c:5"])
        warnings = [f for f in self.result["findings"] if f["category"].startswith("Vita runtime risk:")]
        self.assertEqual(len(warnings), 3)
        self.assertIn("main.c:3", self.result["details_text"])
        self.assertEqual({f["severity"] for f in warnings}, {"warning"})

    def test_restoring_the_screen_and_comments_are_ignored(self):
        found = self.risks(main=RENDERER + (
            "void draw(void) {\n"
            "  SDL_SetRenderTarget(renderer, NULL);\n"
            "  SDL_SetRenderTarget(renderer,0);\n"
            "  // SDL_RenderReadPixels(renderer);\n"
            "  /* SDL_StartTextInput(); */\n"
            "}\n"))
        self.assertEqual(found, {})

    def test_keyboard_screen_without_pad_events(self):
        found = self.risks(
            main=RENDERER,
            menu="void m(SDL_Event e) { if (e.type == SDL_KEYDOWN) next(); }\n",
            game="void g(SDL_Event e) { if (e.type == SDL_KEYDOWN || e.type == SDL_JOYBUTTONDOWN) go(); }\n",
        )
        self.assertEqual(found["keyboard-only-screens"]["where"], ["menu.c:1"])
        self.assertIn("game.c", found["keyboard-only-screens"]["risk"])
        self.assertEqual(found["keyboard-only-screens"]["severity"], "info")

    def test_keyboard_only_project_is_a_warning(self):
        found = self.risks(main=RENDERER, menu="void m(SDL_Event e) { if (e.type == SDL_KEYDOWN) next(); }\n")
        self.assertEqual(found["keyboard-only-screens"]["severity"], "warning")
        self.assertIn("Build package does this for you", found["keyboard-only-screens"]["fix"])

    def test_target_creation_sites_come_first(self):
        found = self.risks(
            a_draw=RENDERER + "void d(void) { SDL_SetRenderTarget(renderer, t); }\n",
            b_make="SDL_Texture *m(void) {\n  return SDL_CreateTexture(renderer, fmt,\n"
                   "      SDL_TEXTUREACCESS_TARGET, 8, 8); }\n",
            c_check="int c(void) { return access == SDL_TEXTUREACCESS_TARGET; }\n",
        )
        self.assertEqual(found["render-targets"]["where"], ["b_make.c:2", "a_draw.c:2"])
        self.assertEqual(found["render-targets"]["count"], 2)

    def test_polled_pad_buttons_count_as_pad_handling(self):
        found = self.risks(main=RENDERER, game=(
            "void g(SDL_Event e) { if (e.type == SDL_KEYDOWN) go();\n"
            "  if (SDL_GameControllerGetButton(pad, 0)) go(); }\n"))
        self.assertEqual(found, {})

    def test_no_sdl_renderer_means_no_findings(self):
        found = self.risks(main="void draw(void) { SDL_SetRenderTarget(renderer, label); }\n")
        self.assertEqual(found, {})

    def test_a_renderer_made_together_with_its_window_counts(self):
        found = self.risks(main="void init(void) { SDL_CreateWindowAndRenderer(960, 544, 0, &window, &renderer); }\n"
                                "void draw(void) { SDL_SetRenderTarget(renderer, label); }\n")
        self.assertEqual(found["render-targets"]["where"], ["main.c:2"])

    def test_read_limit_still_applies(self):
        (self.root / "main.c").write_text(RENDERER, encoding="utf-8")
        result = run_inspection("source", self.root, Limits(max_source_read_bytes=8))
        self.assertEqual(result["status"], "error", result)
