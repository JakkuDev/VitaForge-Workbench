"""How a draft's controls are chosen from the game's code, and changed afterwards."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vitaforge.core import controls, port_draft
from vitaforge.core.projects import ProjectStore, Workspace

try:
    import tkinter as tk
    from vitaforge.ui import app as app_module
except ImportError:
    tk = None

CLICKS = "case SDL_MOUSEBUTTONDOWN: "


class LayoutTests(unittest.TestCase):
    def choose(self, code, pointer=True):
        return controls.choose(code, "KEY" in code or "SCANCODE" in code, pointer)

    def test_every_layout_covers_every_input_with_something_the_window_offers(self):
        for name, layout in controls.LAYOUTS.items():
            self.assertEqual(set(layout), set(controls.INPUTS), name)
            self.assertLessEqual(set(layout.values()), set(controls.ACTIONS), name)

    def test_a_game_played_with_clicks_gets_a_pointer_even_if_it_has_shortcut_keys(self):
        kind, layout = self.choose(CLICKS + "SDL_KEYDOWN SDLK_ESCAPE SDLK_r SDLK_n")
        self.assertEqual((kind, layout), ("Mouse game", controls.MOUSE))

    def test_a_game_with_keys_and_clicks_gets_both(self):
        kind, layout = self.choose(CLICKS + "SDL_KEYDOWN SDLK_LEFT SDLK_RIGHT SDLK_SPACE")
        self.assertEqual(kind, "Keyboard and mouse game")
        self.assertEqual((layout["stick left"], layout["right stick left"], layout["cross"], layout["r"]),
                         ("Left", "Pointer left", "Space", "Left click"))
        self.assertEqual(self.choose(CLICKS + "SDL_KEYDOWN SDLK_LEFT")[1]["cross"], "Left click")

    def test_no_pointer_where_it_could_not_be_drawn(self):
        self.assertEqual(self.choose(CLICKS + "SDL_KEYDOWN SDLK_r", pointer=False)[0], "Keyboard game")

    def test_letters_for_moving_and_action_keys_the_game_reads(self):
        layout = self.choose("SDL_KEYDOWN SDL_SCANCODE_W SDL_SCANCODE_A SDL_SCANCODE_S SDL_SCANCODE_D SDLK_x SDLK_z")[1]
        self.assertEqual([layout[k] for k in ("up", "down", "left", "stick right")], ["W", "S", "A", "D"])
        self.assertEqual((layout["cross"], layout["square"], layout["triangle"]), ("Z", "X", "Left Alt"))
        layout = self.choose("SDL_KEYDOWN SDLK_LEFT SDLK_RIGHT SDLK_SPACE SDLK_w SDLK_a SDLK_s SDLK_d SDLK_LCTRL")[1]
        self.assertEqual((layout["left"], layout["cross"], layout["square"]), ("Left", "Space", "Left Ctrl"))

    def test_letters_count_as_moving_unless_left_and_right_are_read(self):
        for code, expected in (("SDL_KEYDOWN SDLK_w SDLK_a SDLK_s SDLK_d SDLK_UP SDLK_DOWN", "A"),
                               ("SDL_KEYDOWN SDLK_a SDLK_d SDLK_SPACE", "A"),
                               (CLICKS + "SDL_KEYDOWN SDLK_a SDLK_d SDLK_SPACE", "A"),
                               (CLICKS + "SDL_KEYDOWN SDLK_a SDLK_d", "Pointer left"),
                               ("SDL_KEYDOWN SDLK_w SDLK_a SDLK_s SDLK_d SDLK_LEFT SDLK_RIGHT", "Left")):
            self.assertEqual(self.choose(code)[1]["left"], expected, code)

    def test_a_game_that_names_no_keys_keeps_the_usual_ones(self):
        self.assertEqual(controls.choose("SDL_KEYDOWN", True, True)[1], controls.KEYBOARD)


class SettingsTests(unittest.TestCase):
    def test_changing_a_setting_keeps_everything_else(self):
        text = "\ufeff# mine\r\ncross = Space  # jump\r\ncircle=none\r\nCross = Return\r\n"
        self.assertEqual(controls.read_settings(text), {"cross": "Return", "circle": "none"})
        changed = controls.change_settings(text, {"cross": "Left click", "touch": "off"})
        self.assertEqual(changed, "\ufeff# mine\r\ncross = Space  # jump\r\ncircle=none\r\n"
                                  "Cross = Left click\r\ntouch = off\r\n")
        self.assertEqual(controls.change_settings("cross = Space  # jump\n", {"cross": "Z"}), "cross = Z  # jump\n")

    def test_a_drafts_file_reads_back_as_its_layout(self):
        for layout in controls.LAYOUTS.values():
            found = controls.read_settings(port_draft.settings_text(True, True, layout=layout))
            self.assertEqual({name: found[name] for name in controls.INPUTS}, layout)
            self.assertEqual((found["touch"], found["pointer speed"], found["memory"]), ("click", "5", "192"))
            self.assertIsNotNone(controls.direction_of(found, "stick "))

    def test_only_a_draft_with_the_new_code_can_be_changed(self):
        code = (port_draft.RUNTIME / "vitaforge_draft.c").read_text(encoding="utf-8")
        self.assertTrue(controls.can_change(code, port_draft.settings_text(True, True)))
        self.assertFalse(controls.can_change("controls = keys", port_draft.settings_text(True, True)))
        self.assertFalse(controls.can_change(code, port_draft.settings_text()))


@unittest.skipIf(tk is None, "Tk is not installed")
class ControlsWindowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        changed = mock.patch.dict(os.environ, {"VITAFORGE_CONFIG_DIR": str(root / "config")})
        changed.start()
        self.addCleanup(changed.stop)
        store = ProjectStore()
        project = store.create(root / "project", "Fixture")
        source = root / "game"
        source.mkdir()
        (source / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        store.attach(project, "source", source)
        Workspace().remember(project)
        self.kept = project.root / port_draft.draft_folder(source)
        self.settings = self.kept / port_draft.ADDED_SETTINGS
        try:
            self.window = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no window can be opened: {exc}")
        self.addCleanup(self.window.destroy)

    def dialog(self):
        app = app_module.VitaForgeApp(self.window)
        self.window.update()
        self.assertIsNone(app._control_settings(app.project, Path(app.project.artifacts["source"]["path"])))
        self.settings.parent.mkdir(parents=True)
        (self.settings.parent / "vitaforge_draft.c").write_bytes((port_draft.RUNTIME / "vitaforge_draft.c").read_bytes())
        self.settings.write_text(port_draft.settings_text(True, True), encoding="utf-8")
        with mock.patch.object(app_module, "wsl_distribution", return_value=None):
            app._open_build_dialog()
        found = app._control_settings(app.project, Path(app.project.artifacts["source"]["path"]))
        self.assertEqual(found, self.settings)
        app._open_controls(app._build_dialog, found, "game")
        self.window.update()
        return app, app._controls

    def test_choosing_a_kind_and_a_button_saves_them(self):
        app, dialog = self.dialog()
        self.assertIn("Keyboard game", dialog.buttons["kind"].cget("text"))
        dialog.change({**controls.MOUSE, "controls": "keys"})
        self.assertIn("Mouse game", dialog.buttons["kind"].cget("text"))
        dialog.change({"cross": "Z"})
        self.assertIn("Your own mix", dialog.buttons["kind"].cget("text"))
        edited = self.settings.read_text(encoding="utf-8").replace("memory = 192", "memory = 160")
        self.settings.write_text(edited, encoding="utf-8")  # while the window is open
        dialog.save()
        found = controls.read_settings(self.settings.read_text(encoding="utf-8"))
        self.assertEqual({name: found[name] for name in controls.INPUTS}, {**controls.MOUSE, "cross": "Z"})
        self.assertEqual(found["memory"], "160")
        self.window.update()
        self.assertTrue(app._build_dialog.winfo_exists())

    def test_the_games_own_controls_switch_the_buttons_off_but_not_touch(self):
        _, dialog = self.dialog()
        dialog.change({"controls": "off"})
        self.assertTrue(dialog.buttons["cross"].instate(["disabled"]))
        self.assertTrue(dialog.buttons["touch"].instate(["!disabled"]))
        dialog.save()
        self.assertEqual(controls.read_settings(self.settings.read_text(encoding="utf-8"))["controls"], "off")


if __name__ == "__main__":
    unittest.main()
