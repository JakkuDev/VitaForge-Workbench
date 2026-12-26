"""The code a draft adds for screen scaling and buttons, run on the PC against stand-ins for SDL and the pad."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from vitaforge.core import controls, port_draft

STAND_INS = Path(__file__).resolve().parent / "draft_runtime"
GCC = shutil.which("gcc") if os.name != "nt" else None


@unittest.skipUnless(GCC, "needs gcc on Linux")
class DraftRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name)
        cls.harness = cls.root / "harness"
        built = subprocess.run(
            [GCC, "-std=gnu11", "-Wall", "-Wextra", "-Werror", f"-I{STAND_INS}",
             '-DVFD_SETTINGS_PATH="settings.txt"', str(STAND_INS / "harness.c"),
             str(port_draft.RUNTIME / "vitaforge_draft.c"), "-o", str(cls.harness)],
            capture_output=True, text=True)
        if built.returncode:
            raise AssertionError(built.stderr)

    def test_a_frame_still_being_drawn_is_not_overwritten(self):
        harness = self.root / "frames"
        built = subprocess.run(
            [GCC, "-std=gnu11", "-Wall", "-Wextra", "-Werror", f"-I{STAND_INS}", str(STAND_INS / "frames_harness.c"),
             str(port_draft.RUNTIME / "vitaforge_frames.c"), "-o", str(harness)], capture_output=True, text=True)
        self.assertEqual(built.returncode, 0, built.stderr)
        ran = subprocess.run([str(harness)], capture_output=True, text=True, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stdout)

    def run_scenario(self, name, screen=True, controls=True, settings=None, layout=controls.KEYBOARD):
        folder = self.root / f"{name}-{screen}-{controls}"
        folder.mkdir(exist_ok=True)
        (folder / "settings.txt").write_bytes((settings or port_draft.settings_text(screen, controls, layout=layout)).encode())
        ran = subprocess.run([str(self.harness), name], cwd=folder, capture_output=True, text=True, timeout=30)
        self.assertEqual(ran.returncode, 0, f"{name}: {ran.stdout}{ran.stderr}")

    def test_a_small_window_fills_the_screen_without_stretching(self):
        self.run_scenario("fit")
        self.run_scenario("shapes")

    def test_a_game_that_fills_the_screen_itself_is_left_alone(self):
        self.run_scenario("own-scaling")

    def test_the_screen_setting_turns_scaling_off(self):
        self.run_scenario("off", screen=False)

    def test_the_software_renderer_is_left_alone(self):
        self.run_scenario("software")

    def test_window_changes_are_followed(self):
        self.run_scenario("resize")

    def test_the_games_drawing_settings_survive_each_frame(self):
        self.run_scenario("state")

    def test_touches_land_where_the_picture_is(self):
        self.run_scenario("pointer")

    def test_finger_touches_stay_in_place_from_frame_to_frame(self):
        self.run_scenario("finger")

    def test_taps_land_correctly_with_the_games_own_logical_size(self):
        self.run_scenario("logical-tap")

    def test_a_logical_size_set_while_fullscreen_is_not_applied_twice(self):
        self.run_scenario("fullscreen-logical")

    def test_destroying_the_texture_being_drawn_to_keeps_the_picture_scaled(self):
        self.run_scenario("destroy-target")

    def test_a_tap_on_a_black_bar_stays_inside_the_window(self):
        self.run_scenario("bars")

    def test_buttons_and_stick_type_keys(self):
        self.run_scenario("keys")

    def test_a_stick_moves_a_pointer_and_buttons_click(self):
        self.run_scenario("pointer-moves", layout=controls.MOUSE)

    def test_the_pointer_gives_way_to_a_finger_and_comes_back(self):
        self.run_scenario("pointer-touch", layout=controls.MOUSE)

    def test_touch_clicks_unless_turned_off(self):
        self.run_scenario("touch-off", settings="controls = keys\ntouch = off\n")

    def test_a_beginners_changes_are_read(self):
        # Saved by Notepad: a byte-order mark and Windows line ends.
        text = "\ufeff# mine\r\ncontrols = keys\r\n  Cross = Return  # confirm\r\ncircle=none\r\n" \
               "square = Banana\r\nwibble = P\r\nscreen = yes please\r\n"
        self.run_scenario("custom-keys", settings=text)

    def test_controls_off_leaves_the_games_controls_alone(self):
        self.run_scenario("no-controls", controls=False)


if __name__ == "__main__":
    unittest.main()
