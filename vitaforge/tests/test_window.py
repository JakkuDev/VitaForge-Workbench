"""The real window, with its message boxes answered. Skipped where no window can be opened."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vitaforge.core.projects import ProjectStore, Workspace
from vitaforge.core.service import InspectionService, artifact_metadata
from vitaforge.tests.helpers import make_pe, make_source
from vitaforge.tests.test_ask_ai import build, error

try:
    import tkinter as tk
    from tkinter import ttk
    from vitaforge.ui import app as app_module
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Tk is not installed")
class WindowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        changed = mock.patch.dict(os.environ, {"VITAFORGE_CONFIG_DIR": str(self.root / "config")})
        changed.start()
        self.addCleanup(changed.stop)
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "project", "Fixture")
        self.store.attach(self.project, "source", make_source(self.root / ("a long source folder name " * 3).strip()))

    def open_window(self, size="1040x700"):
        Workspace().remember(self.project)
        try:
            window = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no window can be opened: {exc}")
        self.addCleanup(window.destroy)
        app = app_module.VitaForgeApp(window)
        if size:
            window.geometry(size)
        window.update()
        return app

    def test_an_out_of_date_window_explains_reloads_and_then_works(self):
        app = self.open_window()
        other = make_source(self.root / "other")
        self.store.attach(self.store.open(self.project.root), "source", other)
        with mock.patch.object(app_module.messagebox, "showerror") as shown, \
                mock.patch.object(app_module, "InspectionJob") as job:
            app._start_inspection("source")
            job.assert_not_called()
            self.assertIn("now shows the current project", shown.call_args.args[1])
            self.assertEqual(Path(app.project.artifacts["source"]["path"]), other)
            app._start_inspection("source")
            job.assert_called_once()
            self.assertEqual(shown.call_count, 1)

    def test_a_package_that_cannot_be_added_does_not_hide_the_saved_result(self):
        app = self.open_window()
        result = InspectionService(self.store).inspect(app.project, "source")
        app._job = job = mock.Mock(spec=app_module.BuildJob, files={}, package_path=str(self.root / "built.vpk"),
                                   source=Path(app.project.artifacts["source"]["path"]))
        job.poll.return_value = {}
        with mock.patch.object(app_module.messagebox, "showerror") as shown, \
                mock.patch.object(app_module.packaging, "build_result", return_value=result), \
                mock.patch.object(app.store, "attach", side_effect=OSError("in use")):
            app._poll_task(app.project)
        self.assertEqual(shown.call_args.args[0], "Package not added")
        self.assertIn(job.package_path, shown.call_args.args[1])
        self.assertEqual([entry["id"] for entry in app._report_entries], [result["id"]])

    def test_closing_is_called_off_if_the_run_cannot_be_canceled(self):
        app = self.open_window()
        app._job = mock.Mock(spec=["cancel"], **{"cancel.side_effect": OSError("disk full")})
        app._close()
        self.assertFalse(app._closing)
        app._job = None

    def test_a_change_during_a_run_is_explained_and_the_next_run_is_saved(self):
        app = self.open_window()
        service = InspectionService(self.store)
        result = service.inspect(app.project, "source")
        self.store.attach(self.store.open(self.project.root), "source", make_source(self.root / "other"))
        with mock.patch.object(app_module.messagebox, "showerror") as shown:
            app._job = mock.Mock(spec=["poll"], **{"poll.return_value": result})
            app._poll_task(app.project)
            self.assertIn("was not saved", shown.call_args.args[1])
            self.assertFalse(app.busy)
            app._job = mock.Mock(spec=["poll"], **{"poll.return_value": service.inspect(app.project, "source")})
            app._poll_task(app.project)
            self.assertEqual(shown.call_count, 1)
        self.assertEqual(len(self.store.open(self.project.root).reports), 1)

    def press(self, app, name):
        """A real click in the middle of a button, tab or row."""
        x0, y0, x1, y1 = app.scene.targets[name].box
        where = {"x": int(x0 + x1) // 2, "y": int(y0 + y1) // 2}
        for event in ("<Motion>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            app.scene.event_generate(event, **where)

    @staticmethod
    def words(app):
        return "\n".join(app.scene.itemcget(item, "text") for item in app.scene.find_withtag("text"))

    def test_every_recent_project_can_be_reached(self):
        for number in range(8):
            folder = self.root / f"a folder with a rather long name for project {number}"
            Workspace().remember(self.store.create(folder, f"Project {number} with a name too long for one line"))
        self.project = self.store.open(folder)
        app = self.open_window()
        rows = [target for name, target in app.scene.targets.items() if name.startswith("project:")]
        self.assertEqual(len(rows), 8)
        area = app.scene.areas["projects"]
        self.assertGreater(rows[-1].box[3], area.box[3])
        self.assertIsNone(app.scene.target_at(rows[-1].box[0] + 5, rows[-1].box[1] + 5))
        app.scene.focus_on(rows[-1].name)
        self.assertLessEqual(rows[-1].box[3], area.box[3])
        self.press(app, rows[-1].name)
        self.assertEqual(app.project.name, rows[-1].text)

    def test_clicking_projects_moves_only_the_highlight(self):
        for name in ("Second", "Third"):
            Workspace().remember(self.store.create(self.root / name, name))
        app = self.open_window()

        def rows():
            return {name: target.box for name, target in app.scene.targets.items() if name.startswith("project:")}
        before = rows()
        self.assertEqual(len(before), 3)
        for name in [*reversed(before), *before]:
            self.press(app, name)
            self.assertEqual(f"project:{app.project.root}", name)
            self.assertEqual(list(rows().items()), list(before.items()))
        self.press(app, list(before)[1])
        window = tk.Tk()
        self.addCleanup(window.destroy)
        self.assertEqual(app_module.VitaForgeApp(window).project.root, app.project.root)

    def test_the_open_project_is_scrolled_into_view(self):
        projects = [self.store.create(self.root / f"a folder with a rather long name {n}", f"Project {n}") for n in range(8)]
        for project in projects:
            Workspace().remember(project)
        Workspace().remember(projects[0])
        app = self.open_window()
        for project in (projects[0], projects[7], projects[0]):
            app._open_project_path(project.root)
            app.root.update()
            row, area = app.scene.targets[f"project:{project.root}"], app.scene.areas["projects"]
            self.assertGreaterEqual(row.box[1], area.box[1])
            self.assertLessEqual(row.box[3], area.box[3])

    def test_history_shows_whole_entries_and_follows_clicks_and_keys(self):
        service = InspectionService(self.store)
        ids = [service.run(self.project, "source")["id"] for _ in range(12)][::-1]
        app = self.open_window()
        app._switch_tab("inspections")
        app.root.update()
        name = self.project.artifacts["source"]["path"].split(os.sep)[-1]
        self.assertIn(name, self.words(app).replace("\n", ""))
        self.press(app, f"history:{ids[1]}")
        self.assertEqual(app.selected_report, ids[1])
        app.scene.focus_force()
        app.root.update()
        app.scene.event_generate("<Down>")
        self.assertEqual(app.selected_report, ids[2])
        for _ in range(20):
            app._move_in_history(1)
        self.assertEqual(app.selected_report, ids[-1])
        chosen, area = app.scene.targets[f"history:{ids[-1]}"], app.scene.areas["history"]
        self.assertLessEqual(chosen.box[3], area.box[3])
        self.assertGreaterEqual(chosen.box[1], area.box[1])

    def test_names_are_split_where_a_person_would(self):
        app = self.open_window()
        font = ("Segoe UI", 10)
        for name, together in (("star-hopper-with-a-long-name.vpk", ".vpk"), ("C:\\Games\\Star Hopper\\release.vpk", ".vpk"),
                               ("a_b.tar.gz", "a_b")):
            for width in range(60, 260, 20):
                lines = app.scene.split_name(name, font, width).split("\n")
                self.assertEqual("".join(lines), name)
                self.assertTrue(any(together in line for line in lines), lines)

    def failed_build(self):
        source = Path(self.project.artifacts["source"]["path"])
        return build([error("GL/glew.h: No such file or directory")], artifact_metadata("source", source))

    def test_everything_is_there_before_the_window_is_ever_resized(self):
        app = self.open_window(size=None)
        self.assertIn(f"project:{self.project.root}", app.scene.targets)
        self.assertIn("Fixture", self.words(app))

    def test_the_start_page_offers_a_new_or_existing_project(self):
        with mock.patch.object(Workspace, "remember"):
            app = self.open_window()
        for name, method in (("start-new", "askstring"), ("start-open", "askdirectory")):
            owner = app_module.simpledialog if method == "askstring" else app_module.filedialog
            with mock.patch.object(owner, method, return_value=None) as asked:
                self.press(app, name)
                asked.assert_called_once()

    @staticmethod
    def highlighted(app):
        return [name for name, target in app.scene.targets.items() if target.kind == "primary"]

    def test_an_empty_project_highlights_adding_the_source(self):
        self.project = self.store.create(self.root / "empty", "Empty")
        app = self.open_window()
        self.assertEqual(self.highlighted(app), ["choose:source"])
        targets = app.scene.targets
        self.assertEqual([(targets[name].text, targets[name].enabled) for name in ("check", "build", "test", "help")],
                         [("Needs a file", False), ("Needs source", False), ("Needs a .vpk", False),
                          ("Open AI chat", True)])
        with mock.patch.object(app, "_attach") as attach:
            for kind in ("source", "executable", "vpk"):
                app._draw()
                self.press(app, f"choose:{kind}")
                attach.assert_called_with(kind)

    def test_the_highlight_moves_from_check_to_build_to_help(self):
        app = self.open_window()
        service = InspectionService(self.store)
        for step in ("check", "build", "help"):
            app._activate_project(self.store.open(self.project.root), "")
            self.assertEqual(self.highlighted(app), [step])
            if step == "check":
                service.run(app.project, "source")
            elif step == "build":
                service.save_snapshot(app.project, self.failed_build())

    def test_every_tool_button_does_its_job(self):
        app = self.open_window()
        InspectionService(self.store).save_snapshot(app.project, self.failed_build())
        app._activate_project(app.project, "")
        with mock.patch.object(app, "_start_inspection") as start:
            self.press(app, "check")
            start.assert_called_once_with("source")
        self.press(app, "build")
        self.assertTrue(app._build_dialog.winfo_exists())
        app._build_dialog.destroy()
        self.press(app, "help")
        self.assertEqual(app.current_tab, "chat")
        self.press(app, "sent")
        self.assertIn("GL/glew.h", app.chat._sent_box.get("1.0", "end"))
        app.chat._sent_window.destroy()
        self.press(app, "tab:overview")
        app.scene.areas["page"].scroll_to(10_000)
        self.press(app, "see")
        self.assertEqual(app.current_tab, "inspections")
        self.press(app, "ask")
        self.assertEqual(app.current_tab, "chat")
        self.press(app, "tab:overview")
        self.assertEqual(app.current_tab, "overview")

    def test_with_several_files_checking_asks_which(self):
        self.store.attach(self.project, "executable", make_pe(self.root / "game.exe"))
        app = self.open_window()
        with mock.patch.object(app, "_start_inspection") as start, mock.patch.object(app, "_popup") as popup:
            self.press(app, "check")
            start.assert_not_called()
            items = popup.call_args.args[1]
            self.assertEqual([label for label, _ in items], ["Check source folder", "Check Windows program"])
            items[1][1]()
            start.assert_called_once_with("executable")

    def test_a_result_can_be_saved_in_three_forms_and_run_again(self):
        app = self.open_window()
        service = InspectionService(self.store)
        service.run(app.project, "source")
        service.save_snapshot(app.project, self.failed_build())
        app._activate_project(app.project, "")
        app._switch_tab("inspections")
        with mock.patch.object(app, "_popup") as popup:
            self.press(app, "save")
        for (_, save), ending in zip(popup.call_args.args[1], (".txt", ".md", ".json"), strict=True):
            target = self.root / f"saved{ending}"
            with mock.patch.object(app_module.filedialog, "asksaveasfilename", return_value=str(target)):
                save()
            self.assertIn("glew", target.read_text(encoding="utf-8"))
        with mock.patch.object(app, "_open_build_dialog") as again:
            self.press(app, "again")
            again.assert_called_once_with()
        app._move_in_history(1)
        with mock.patch.object(app, "_start_inspection") as again:
            self.press(app, "again")
            again.assert_called_once_with("source")

    def test_only_cancel_works_during_a_run(self):
        InspectionService(self.store).run(self.project, "source")
        app = self.open_window()
        self.assertNotIn("cancel", app.scene.targets)
        app._set_busy(True, "Working")
        reading = ("tab:", "project:", "history:", "see", "save", "cancel", "help", "ask")
        for tab in ("overview", "inspections"):
            app._switch_tab(tab)
            for name, target in app.scene.targets.items():
                self.assertEqual(target.enabled, name.startswith(reading), name)
        with mock.patch.object(app, "_job", mock.Mock()) as job:
            self.press(app, "cancel")
            job.cancel.assert_called_once_with()
            self.assertFalse(app.scene.targets["cancel"].enabled)
            app._set_status("Still stopping")
        app._set_busy(False)
        self.assertNotIn("cancel", app.scene.targets)
        self.assertIn("Still stopping", self.words(app))

    def test_the_keyboard_reaches_everything_and_only_what_is_shown(self):
        InspectionService(self.store).save_snapshot(self.project, self.failed_build())
        app = self.open_window()
        app.scene.focus_force()
        for tab, there, elsewhere in (("overview", "build", "ask"), ("inspections", "ask", "build"),
                                     ("chat", "sent", "ask")):
            app._switch_tab(tab)
            reached, left = [], app.scene.enter_from(1)
            while app.scene.focused not in reached and len(reached) < 50:
                reached.append(app.scene.focused)
                self.assertTrue(app.scene.targets[app.scene.focused].focused)
                if len(reached) == len(app.scene.in_order()):
                    break
                app.scene.event_generate("<Tab>")
            self.assertEqual(left, "break")
            self.assertEqual(set(reached), {target.name for target in app.scene.in_order()})
            self.assertIn(there, reached)
            self.assertNotIn(elsewhere, app.scene.targets)
        with mock.patch.object(app, "_open_ask_ai") as opened:
            app._switch_tab("inspections")
            app.scene.focus_on("ask")
            app.scene.event_generate("<Return>")
            opened.assert_called_once_with()
        app.scene.focus_on(app.scene.in_order()[-1].name)
        app.scene.move_focus(1)
        app.root.update()
        self.assertEqual(app.root.focus_get(), app._report_text)

    def test_changing_page_or_project_makes_no_widgets(self):
        """Windows paints each widget separately, so a page built of new ones is seen arriving in pieces."""
        other = self.store.create(self.root / "other project", "Other")
        for project in (self.project, other):
            self.store.attach(project, "source", make_source(self.root / project.name))
            InspectionService(self.store).run(project, "source")
        app = self.open_window()

        def widgets():
            return app.root.winfo_children() + app.scene.winfo_children()
        before = widgets()
        for move in (lambda: app._switch_tab("inspections"), lambda: app._open_project_path(other.root),
                     lambda: app._switch_tab("inspections"), lambda: app._switch_tab("chat"), lambda: app._open_project_path(self.project.root),
                     lambda: app._switch_tab("chat"), lambda: app._switch_tab("overview")):
            move()
            app.root.update()
            self.assertEqual(widgets(), before)
        self.assertEqual(before, [app.scene, app._report_text, app.chat.talk, app.chat.entry])

    def test_files_that_move_are_noticed(self):
        app = self.open_window()
        Path(self.project.artifacts["source"]["path"]).rename(self.root / "moved")
        app._switch_tab("overview")
        app._catch_up()
        self.assertFalse(app.scene.targets["build"].enabled)
        self.assertIn("No longer at", self.words(app).replace("\n", ""))

    def test_nothing_is_cut_off_in_the_smallest_window(self):
        InspectionService(self.store).save_snapshot(self.project, self.failed_build())
        app = self.open_window()
        scene = app.scene
        for tab in ("overview", "inspections", "chat"):
            app._switch_tab(tab)
            boxes = []
            for item in scene.find_withtag("text"):
                box, limit = scene.bbox(item), int(scene.itemcget(item, "width"))
                boxes.append((box, scene.itemcget(item, "text")))
                self.assertLessEqual(box[2], scene.winfo_width(), boxes[-1])
                if limit:
                    self.assertLessEqual(box[2] - box[0], limit + 2, boxes[-1])
            for index, (one, words) in enumerate(boxes):
                for other, more in boxes[index + 1:]:
                    clear = one[2] <= other[0] + 2 or other[2] <= one[0] + 2 or one[3] <= other[1] + 1 or other[3] <= one[1] + 1
                    self.assertTrue(clear or scene.areas and "0.8.0" in words + more, (words, more))
            for target in scene.targets.values():
                if target.kind != "row":
                    self.assertLessEqual(scene.width_of(target.text, ("Segoe UI", 10, "bold")), target.home[2] - target.home[0])
        self.assertGreater(app._report_text.winfo_height(), 100)


if __name__ == "__main__":
    unittest.main()
