"""Emulator-test logic against a scripted session. No emulator or Windows is needed."""
import hashlib
import os
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from time import monotonic, sleep
from unittest import mock

from vitaforge.core import emulator
from vitaforge.core.projects import ProjectError, ProjectStore
from vitaforge.core.service import InspectionService
from vitaforge.emu import vita3k_win32, worker as emulator_worker
from vitaforge.tests.helpers import make_vpk
from vitaforge.ui import inspection_job
from vitaforge.ui.inspection_job import EmulatorJob

STEPS = "wait 1\nshot\npress cross\nshot\n"


def frame(shade):
    """A 64x32 picture with some variation, so it does not count as blank."""
    return 64, 32, bytes((shade + x) % 256 for x in range(64 * 32 * 3))


class FakeSession:
    def __init__(self, frames=(frame(0), frame(90)), ready_after=0, die_after_presses=None, log=""):
        self.frames, self.ready_after = list(frames), ready_after
        self.die_after_presses, self.log = die_after_presses, log
        self.presses, self.polls, self.closed, self.dead = [], 0, False, False

    def running(self):
        return not self.dead

    def game_ready(self):
        self.polls += 1
        return not self.dead and self.polls > self.ready_after

    def close_prompts(self):
        pass

    def install_finished(self):
        return True

    def install_activity(self):
        return self.polls

    def install_progress(self):
        return self.polls

    def install_failure(self):
        return None

    def hung(self):
        return False

    def press(self, button, seconds):
        self.presses.append(button)
        if len(self.presses) == self.die_after_presses:
            self.dead = True

    def capture(self):
        return self.frames.pop(0) if len(self.frames) > 1 else self.frames[0]

    def close(self):
        self.closed = True

    def log_text(self):
        return self.log


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def drive(session, text=STEPS):
    clock, saved = Clock(), []
    seen = emulator.run_steps(session, emulator.parse_steps(text), lambda name, *_: saved.append(name),
                              sleep=clock.sleep, clock=clock)
    return seen, saved


def result_for(seen, log="", **environment):
    artifact = {"name": "game.vpk", "path": "game.vpk"}
    package = {"title_id": "VFTE00001", "title": "Fixture", "sha256": "a" * 64, "eboot_sha256": "b" * 64}
    environment.setdefault("installed_eboot_sha256", "b" * 64)
    return emulator.build_result(artifact, package, emulator.parse_steps(STEPS), seen, log, environment)


class StepTests(unittest.TestCase):
    def test_default_and_compact_steps_parse(self):
        self.assertGreater(len(emulator.parse_steps(emulator.DEFAULT_STEPS)), 5)
        self.assertEqual(
            [emulator.describe_step(step) for step in emulator.parse_steps("WAIT 2; hold Right 1.5 # note\nshot")],
            ["wait 2", "hold right 1.5", "shot"],
        )

    def test_bad_steps_name_the_line(self):
        for text, message in (("shot\npress start now", "line 2"), ("press turbo", "unknown button"),
                              ("wait -1", "above 0"), ("wait nan", "above 0"), ("# nothing", "at least one"),
                              ("wait 120\n" * 6, "longer than"), ("shot\n" * 21, "at most")):
            with self.assertRaisesRegex(ProjectError, message):
                emulator.parse_steps(text)

    def test_blank_detection(self):
        self.assertTrue(emulator.is_blank(bytes(64 * 32 * 3)))
        self.assertFalse(emulator.is_blank(frame(0)[2]))


class RunTests(unittest.TestCase):
    def test_game_that_stays_open(self):
        seen, saved = drive(FakeSession(ready_after=3))
        self.assertEqual(saved, ["shot-01.png", "shot-02.png"])
        self.assertEqual((seen["started"], seen["steps_done"], seen["stopped_during"]), (True, 4, None))
        result = result_for(seen)
        self.assertEqual(result["data"]["verdict"], "stayed-up")
        self.assertEqual(result["blockers"], [])
        self.assertEqual([item["severity"] for item in result["findings"]], ["pass"])

    def test_game_that_closes_after_input(self):
        seen, _ = drive(FakeSession(die_after_presses=1))
        self.assertEqual(seen["stopped_during"], "during step 3 (press cross)")
        result = result_for(seen)
        self.assertEqual(result["data"]["verdict"], "stopped")
        self.assertIn("press cross", result["blockers"][0])

    def test_game_that_closes_while_being_captured(self):
        session = FakeSession()

        def die():
            session.dead = True
            raise ProjectError("window closed")

        session.capture = die
        seen, saved = drive(session)
        self.assertEqual((saved, seen["stopped_during"]), ([], "during step 2 (shot)"))
        self.assertEqual(result_for(seen)["data"]["verdict"], "stopped")

    def test_game_that_never_appears(self):
        session = FakeSession(ready_after=10_000)
        seen, saved = drive(session)
        self.assertEqual((seen["started"], saved, session.presses), (False, [], []))
        self.assertEqual(result_for(seen)["data"]["verdict"], "not-started")

    def test_fault_in_the_log_overrides_an_open_window(self):
        seen, _ = drive(FakeSession())
        log = "[1] |E| [fault]: Invalid Write at 0x0 by thread 71 (pc 0x81000000)\n"
        result = result_for(seen, log)
        self.assertEqual(result["data"]["verdict"], "stopped")
        self.assertIn("Invalid Write", result["details_text"])
        self.assertEqual(result["blockers"],
                         ["Vita3K logged a fatal fault: Invalid Write at 0x0 by thread 71 (pc 0x81000000)"])
        self.assertEqual(result_for(seen, "|C| PC is 0x0 in thread 3, ending the app")["data"]["verdict"], "stopped")
        self.assertEqual(result_for(seen, "|E| Invalid title id")["data"]["verdict"], "stayed-up")

    def test_the_games_own_messages_are_reassembled(self):
        stamp = "[01:00:00.000] |T| [write_file]: *** TTY: "
        entries = ["ERROR: ", "Could not open ", "save.conf", "", "ready", ""]  # "" is a newline
        for ending in ("\n", "\r\r\n"):  # as written on Linux and, observed, on Windows
            log = "".join(stamp + entry + ending for entry in entries)
            log += "[01:00:01.000] |I| [io]: unrelated" + ending
            self.assertEqual(emulator.game_output(log), ["ERROR: Could not open save.conf", "ready"])
        seen, _ = drive(FakeSession())
        result = result_for(seen, log)
        self.assertIn("Could not open save.conf", result["details_text"])
        self.assertEqual([f["severity"] for f in result["findings"] if f["category"] == "The game reported errors"],
                         ["warning"])

    def test_only_a_missing_file_is_said_to_be_harmless(self):
        seen, _ = drive(FakeSession())
        for line, harmless in (("failed: Couldn't open gfx/a_0.png: No such file or directory", True),
                               ("ERROR: Could not open save.conf", True), ("ERROR: controller not found", False),
                               ("Error: cannot open audio device", False)):
            log = f"[01:00:00.000] |I| [write_]: *** TTY: {line}\n"
            said = next(item["message"] for item in result_for(seen, log)["findings"]
                        if item["category"] == "The game reported errors")
            self.assertEqual("can be harmless" in said, harmless, said)

    def test_blank_and_unchanged_screens_are_warnings(self):
        seen, _ = drive(FakeSession(frames=[(64, 32, bytes(64 * 32 * 3))]))
        categories = [item["category"] for item in result_for(seen)["findings"]]
        self.assertIn("Blank screen", categories)
        self.assertIn("No visible reaction", categories)
        said = next(item["message"] for item in result_for(seen)["findings"] if item["category"] == "No visible reaction")
        self.assertIn("only react to touch", said)

    def test_a_different_installed_build_is_not_a_pass(self):
        seen, _ = drive(FakeSession())
        result = result_for(seen, installed_eboot_sha256="c" * 64)
        self.assertEqual(result["data"]["verdict"], "not-started")
        self.assertTrue(result["blockers"])


class StopTests(unittest.TestCase):
    """Cancel must not close Vita3K while it is installing: it deletes the old copy first."""

    def stopped(self, session, stopping, text=STEPS):
        clock, messages = Clock(), []
        seen = emulator.run_steps(session, emulator.parse_steps(text), lambda *_: None, progress=messages.append,
                                  sleep=clock.sleep, clock=clock, stopping=lambda: stopping(clock))
        return seen, messages, clock

    def test_an_install_in_progress_is_finished_and_no_steps_run(self):
        session = FakeSession(ready_after=8)
        session.install_finished = lambda: True  # installed, but still starting: not yet safe to close
        seen, messages, _ = self.stopped(session, lambda clock: True)
        self.assertEqual(session.polls, 9)  # waited for the game window
        self.assertEqual((session.presses, seen["steps_done"], seen["canceled"]), ([], 0, True))
        self.assertIn("Finishing the install, then closing", messages)

    def test_a_finished_install_is_enough_when_no_window_appears_for_a_while(self):
        session = FakeSession(ready_after=10 ** 9)
        answers = iter([False, False, True])
        session.install_finished = lambda: next(answers)
        seen, _, clock = self.stopped(session, lambda clock: True)
        self.assertEqual((seen["canceled"], seen["started"]), (True, False))
        self.assertTrue(emulator.BOOT_SECONDS <= clock.now < emulator.BOOT_SECONDS + 5)

    def test_a_long_wait_ends_when_asked(self):
        seen, _, clock = self.stopped(FakeSession(), lambda clock: clock.now >= 2, "wait 100\nshot\n")
        self.assertTrue(seen["canceled"])
        self.assertLess(clock.now, 4)

    def test_canceling_a_test_asks_the_worker_to_stop_and_waits_for_it(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        finished = Path(temporary.name) / "install-finished"
        worker = ("import sys, time; from pathlib import Path\n"
                  "out, marker = Path(sys.argv[1]), Path(sys.argv[2])\n"
                  "(out / 'ready').touch()\n"
                  "while not (out / 'stop').exists(): time.sleep(0.02)\n"
                  "time.sleep(1); marker.touch()\n")

        class Job(EmulatorJob):
            def command(self, project_root, kind):
                return [sys.executable, "-c", worker, str(self.output.parent), str(finished)]

        for how in ("cancel", "timeout"):
            with self.subTest(how):
                finished.unlink(missing_ok=True)
                job = Job(Path(temporary.name), STEPS, 60)
                until = monotonic() + 20
                while not job.output.with_name("ready").exists() and monotonic() < until:
                    sleep(0.02)
                if how == "cancel":
                    job.cancel()
                else:
                    job.deadline = 0
                with self.assertRaisesRegex(ProjectError, "canceled|timed out"):
                    while monotonic() < until and job.poll() is None:
                        sleep(0.02)
                self.assertTrue(finished.exists(), "the worker was killed instead of asked to stop")

    def test_a_worker_that_does_not_stop_is_forced_after_the_limit(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        class Job(EmulatorJob):
            CANCEL_GRACE_SECONDS = 1

            def command(self, project_root, kind):
                return [sys.executable, "-c", "import time; time.sleep(60)"]

        job = Job(Path(temporary.name), STEPS, 60)
        job.cancel()
        self.assertIsNone(job.process.poll(), "forced at once")
        began = monotonic()
        with self.assertRaises(ProjectError):
            while monotonic() < began + 20 and job.poll() is None:
                sleep(0.02)
        self.assertGreaterEqual(monotonic() - began, 0.9)
        self.assertLess(monotonic() - began, 10)


class SlowInstallTests(unittest.TestCase):
    """Vita3K deletes the old copy first, so an install that is still moving is never closed."""

    def run_install(self, installed_after, window_after=None, activity=None, stopping=lambda now: False):
        clock, session = Clock(), FakeSession()
        session.install_finished = lambda: installed_after is not None and clock.now >= installed_after
        session.install_activity = lambda: activity(clock.now) if activity else int(clock.now)
        session.game_ready = lambda: window_after is not None and clock.now >= window_after
        messages = []
        seen = emulator.run_steps(session, emulator.parse_steps("shot"), lambda *_: None, progress=messages.append,
                                  sleep=clock.sleep, clock=clock, stopping=lambda: stopping(clock.now))
        return seen, clock.now, messages

    def test_an_install_longer_than_the_window_limit_is_waited_for(self):
        seen, _, messages = self.run_install(installed_after=600, window_after=610)
        self.assertTrue(seen["started"])
        self.assertEqual(messages[0], "Installing in Vita3K…")

    def test_the_window_limit_starts_when_the_install_finishes(self):
        self.assertTrue(self.run_install(installed_after=170, window_after=300)[0]["started"])
        seen, ended, _ = self.run_install(installed_after=600)
        self.assertEqual((seen["started"], seen["stalled"]), (False, False))
        self.assertAlmostEqual(ended, 600 + emulator.START_TIMEOUT_SECONDS, delta=2)

    def test_only_an_install_that_stops_moving_is_given_up(self):
        seen, ended, _ = self.run_install(installed_after=None, activity=lambda now: 0)
        self.assertEqual((seen["stalled"], seen["canceled"]), (True, False))
        self.assertAlmostEqual(ended, emulator.INSTALL_STALL_SECONDS, delta=2)
        self.assertGreaterEqual(emulator.INSTALL_STALL_SECONDS, 180)
        # Moving only every four minutes is still moving.
        seen, _, _ = self.run_install(installed_after=1500, window_after=1501,
                                      activity=lambda now: int(now // 240))
        self.assertEqual((seen["started"], seen["stalled"]), (True, False))

    def test_cancel_waits_for_a_slow_install(self):
        seen, ended, messages = self.run_install(installed_after=900, stopping=lambda now: now >= 10)
        self.assertEqual((seen["canceled"], seen["stalled"], seen["started"]), (True, False, False))
        self.assertGreaterEqual(ended, 900 + emulator.BOOT_SECONDS)
        self.assertEqual(messages[-1], "Finishing the install, then closing")

    def test_a_stalled_install_is_reported_as_possibly_incomplete(self):
        seen, _, _ = self.run_install(installed_after=None, activity=lambda now: 0)
        result = result_for(seen, installed_eboot_sha256=None)
        self.assertEqual(result["data"]["verdict"], "not-started")
        self.assertEqual([f["category"] for f in result["findings"] if f["severity"] == "blocker"],
                         ["Install stalled"])
        self.assertIn("incomplete", result["blockers"][0])

    def test_the_apps_limits_start_again_while_the_worker_waits_on_an_install(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        finished = Path(temporary.name) / "install-finished"
        # Stands for a worker waiting two seconds on an install, saying so as it goes.
        worker = ("import sys, time; from pathlib import Path\n"
                  "out, marker = Path(sys.argv[1]), Path(sys.argv[2])\n"
                  "for beat in range(20):\n"
                  "    (out / 'installing').write_text(str(beat)); time.sleep(0.1)\n"
                  "marker.touch()\n")

        class Job(EmulatorJob):
            CANCEL_GRACE_SECONDS = 0.8

            def command(self, project_root, kind):
                return [sys.executable, "-c", worker, str(self.output.parent), str(finished)]

        for how in ("timeout", "cancel"):
            with self.subTest(how):
                finished.unlink(missing_ok=True)
                job = Job(Path(temporary.name), STEPS, 0.8)
                until = monotonic() + 20
                while not job.output.with_name("installing").exists() and monotonic() < until:
                    sleep(0.02)
                job.poll()
                if how == "cancel":
                    job.cancel()
                with self.assertRaises(ProjectError) as raised:
                    while monotonic() < until and job.poll() is None:
                        sleep(0.02)
                self.assertTrue(finished.exists(), "the worker was killed during the install")
                self.assertNotIn("timed out", str(raised.exception))

    def test_a_canceled_test_still_says_what_happened_to_the_installed_copy(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        worker = ("import json, sys, time; from pathlib import Path\n"
                  "out = Path(sys.argv[1])\n"
                  "while not (out / 'stop').exists(): time.sleep(0.02)\n"
                  "(out / 'outcome.json').write_text(json.dumps({'error': 'ProjectError: ' + sys.argv[2]}))\n")
        said = "Emulator test canceled. The installed copy may be incomplete."

        class Job(EmulatorJob):
            def command(self, project_root, kind):
                return [sys.executable, "-c", worker, str(self.output.parent), said]

        for how, began in (("cancel", "Emulator test canceled."), ("timeout", "Emulator test timed out.")):
            with self.subTest(how):
                job = Job(Path(temporary.name), STEPS, 60)
                if how == "cancel":
                    job.cancel()
                else:
                    job.deadline = 0
                until = monotonic() + 20
                with self.assertRaises(ProjectError) as raised:
                    while monotonic() < until and job.poll() is None:
                        sleep(0.02)
                self.assertEqual(str(raised.exception), f"{began} The installed copy may be incomplete.")

    def test_the_app_passes_the_users_choice_to_the_worker(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        told = Path(temporary.name) / "told"
        worker = ("import sys, time; from pathlib import Path\n"
                  "out, marker = Path(sys.argv[1]), Path(sys.argv[2])\n"
                  "beat = 0\n"
                  "while not (out / 'answer').exists():\n"
                  "    beat += 1; (out / 'installing').write_text(f'{beat} 1'); time.sleep(0.05)\n"
                  "marker.write_text((out / 'answer').read_text())\n")

        class Job(EmulatorJob):
            def command(self, project_root, kind):
                return [sys.executable, "-c", worker, str(self.output.parent), str(told)]

        job = Job(Path(temporary.name), STEPS, 60)
        self.assertIsNone(job.pending_question())
        until = monotonic() + 20
        while job.pending_question() is None and monotonic() < until:
            job.poll()
            sleep(0.02)
        self.assertEqual(job.pending_question(), 1)
        job.answer(2, close=True)  # not the question that is open
        self.assertFalse(job.output.with_name("answer").exists())
        job.answer(1, close=True)
        self.assertIsNone(job.pending_question())
        with self.assertRaises(ProjectError):
            while monotonic() < until and job.poll() is None:
                sleep(0.02)
        self.assertEqual(told.read_text(), "1 close")

    def test_the_last_runs_log_is_not_this_runs_install(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        log = Path(temporary.name) / "vita3k.log"
        log.write_text("[x] installed successfully!\n", encoding="utf-8")
        session = object.__new__(vita3k_win32.Vita3KSession)
        session.exe, session.started_at = log.with_name("Vita3K.exe"), time.time()
        session.previous_log = vita3k_win32.log_stamp(session.exe)
        self.assertFalse(session.install_finished())
        log.write_text("[y] Extracting a\n[y] installed successfully!\n", encoding="utf-8")
        self.assertTrue(session.install_finished())

    @unittest.skipUnless(os.name == "nt", "reads Windows process counters")
    def test_writing_files_counts_as_install_progress(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        writer = ("import sys, time; from pathlib import Path\n"
                  "time.sleep(1); (Path(sys.argv[1]) / 'big').write_bytes(bytes(8 << 20)); time.sleep(30)\n")
        session = object.__new__(vita3k_win32.Vita3KSession)
        session.exe, session.api = folder / "Vita3K.exe", vita3k_win32._Api()
        session.process = subprocess.Popen([sys.executable, "-c", writer, str(folder)])
        self.addCleanup(session.process.wait)
        self.addCleanup(session.process.kill)
        before, until = session.install_activity(), monotonic() + 20
        while session.install_activity() == before and monotonic() < until:
            sleep(0.1)
        self.assertGreaterEqual(session.install_activity()[1] - before[1], 7)


class SleepTests(unittest.TestCase):
    """Time the PC spends asleep is not time in which an install could have moved."""

    def run_install(self, asleep_at, installed_after, window_after):
        """An install that gets somewhere every 100 seconds awake, on a PC that sleeps for an hour part way."""
        clock, session, awake = Clock(), FakeSession(), [0.0]

        def sleep(seconds):
            clock.sleep(seconds)
            awake[0] += seconds
            if awake[0] == asleep_at:
                clock.now += 3600

        session.install_finished = lambda: awake[0] >= installed_after
        session.install_activity = session.install_progress = lambda: int(awake[0] // 100)
        session.game_ready = lambda: awake[0] >= window_after
        return emulator.run_steps(session, emulator.parse_steps("shot"), lambda *_: None, sleep=sleep, clock=clock)

    def test_waking_up_does_not_make_an_install_look_stalled(self):
        seen = self.run_install(asleep_at=10, installed_after=250, window_after=260)
        self.assertEqual((seen["stalled"], seen["started"]), (False, True))

    def test_time_asleep_does_not_use_up_the_wait_for_the_game_window(self):
        self.assertTrue(self.run_install(asleep_at=20, installed_after=10, window_after=100)["started"])

    def test_the_apps_limits_leave_out_time_asleep(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        class Job(EmulatorJob):
            def command(self, project_root, kind):
                return [sys.executable, "-c", "import time; time.sleep(60)"]

        clock = Clock()
        with mock.patch.object(inspection_job, "monotonic", clock):
            job = Job(Path(temporary.name), STEPS, 600)
            self.addCleanup(job.temporary.cleanup)
            self.addCleanup(job.process.wait)
            self.addCleanup(job.process.kill)
            job.poll()
            clock.now += 3600
            job.poll()
            self.assertIsNone(job.cancel_reason, "timed out because the PC slept")
            job.cancel()
            job.poll()
            clock.now += 3600
            job.poll()
            with self.assertRaises(subprocess.TimeoutExpired, msg="forced closed because the PC slept"):
                job.process.wait(1)

    def test_closing_is_not_forced_because_the_pc_slept(self):
        clock, waits = Clock(), []

        class Process:
            killed = False

            def poll(self):
                return None

            def wait(self, seconds):
                waits.append(seconds)
                if len(waits) == 1:
                    clock.now += 3600  # asleep while waiting for Vita3K to go
                    raise subprocess.TimeoutExpired("Vita3K", seconds)

            def kill(self):
                self.killed = True

        session = object.__new__(vita3k_win32.Vita3KSession)
        session.process, session.api, session._windows = Process(), mock.Mock(), lambda: []
        with mock.patch.object(vita3k_win32.time, "monotonic", clock):
            session.close()
        self.assertEqual((len(waits), session.process.killed), (2, False))


class EndlessWaitTests(unittest.TestCase):
    """A failed install can leave Vita3K open at its home screen, still writing the odd line to its log."""

    LIMIT = 5000

    def run_install(self, progress=lambda now: 0, failure=lambda now: None, answers=None, stopping=lambda now: False,
                    installed_after=None):
        clock, session, self.questions = Clock(), FakeSession(), []
        answers = answers or {}

        def sleep(seconds):
            clock.sleep(seconds)
            if clock.now > self.LIMIT:
                raise AssertionError(f"still waiting after {self.LIMIT} seconds")

        def installing(question=0):
            if question != (self.questions[-1][1] if self.questions else 0):
                self.questions.append((clock.now, question))

        def answer(number):
            when, reply = answers.get(number, (0, None))
            return reply if clock.now >= when else None

        session.install_finished = lambda: installed_after is not None and clock.now >= installed_after
        session.game_ready = lambda: installed_after is not None and clock.now >= installed_after + 1
        session.install_activity = lambda: int(clock.now // 240)  # a little, for ever
        session.install_progress = lambda: progress(clock.now)
        session.install_failure = lambda: failure(clock.now)
        seen = emulator.run_steps(session, emulator.parse_steps("shot"), lambda *_: None, sleep=sleep, clock=clock,
                                  stopping=lambda: stopping(clock.now), installing=installing, answer=answer)
        return seen, clock.now

    def test_the_user_is_asked_when_only_a_little_activity_is_left(self):
        seen, ended = self.run_install(answers={1: (0, "close")})
        self.assertEqual([number for _, number in self.questions], [1, 0])  # asked, then taken away
        self.assertAlmostEqual(self.questions[0][0], emulator.INSTALL_STALL_SECONDS, delta=2)
        self.assertEqual((seen["gave_up"], seen["stalled"], seen["started"]), (True, False, False))
        self.assertLess(ended, emulator.INSTALL_STALL_SECONDS + 3)

    def test_the_user_is_asked_after_cancel_too(self):
        seen, _ = self.run_install(answers={1: (0, "close")}, stopping=lambda now: now >= 10)
        self.assertEqual((seen["canceled"], seen["gave_up"]), (True, True))

    def test_nothing_is_closed_until_the_user_says_so(self):
        seen, ended = self.run_install(answers={1: (0, "wait"), 2: (0, "wait"), 3: (2000, "close")})
        self.assertEqual([number for _, number in self.questions if number], [1, 2, 3])
        self.assertGreaterEqual(ended, 2000)
        self.assertTrue(seen["gave_up"])

    def test_the_question_goes_when_the_install_moves_again(self):
        seen, _ = self.run_install(progress=lambda now: 0 if now < 400 else int(now // 200),
                                   installed_after=1000, answers={1: (450, "close")})
        self.assertEqual([number for _, number in self.questions], [1, 0])
        self.assertAlmostEqual(self.questions[1][0], 400, delta=2)
        self.assertEqual((seen["gave_up"], seen["started"]), (False, True))

    def test_an_install_that_keeps_getting_somewhere_is_never_questioned(self):
        seen, _ = self.run_install(progress=lambda now: int(now // 240), installed_after=1500)
        self.assertEqual((self.questions, seen["started"]), ([], True))

    def test_an_install_vita3k_says_failed_is_ended_without_asking(self):
        seen, ended = self.run_install(failure=lambda now: "Failed to extract a: bad data" if now >= 2 else None)
        self.assertLess(ended, 30)
        self.assertEqual(self.questions, [])
        result = result_for(seen, installed_eboot_sha256=None)
        self.assertEqual(result["data"]["verdict"], "not-started")
        self.assertEqual([f["category"] for f in result["findings"] if f["severity"] == "blocker"], ["Install failed"])
        self.assertIn("Failed to extract a: bad data. Any copy", result["blockers"][0])

    def test_closing_at_the_users_request_is_reported_as_possibly_incomplete(self):
        seen, _ = self.run_install(answers={1: (0, "close")})
        result = result_for(seen, installed_eboot_sha256=None)
        self.assertEqual([f["category"] for f in result["findings"] if f["severity"] == "blocker"],
                         ["Install not finished"])
        self.assertIn("incomplete", result["blockers"][0])


class InstallLogTests(unittest.TestCase):
    """Lines as Vita3K 4725 writes them; on Windows they end in CR CR LF."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.app = self.folder / "ux0" / "app" / "VFTE00001"
        self.app.mkdir(parents=True)
        self.session = object.__new__(vita3k_win32.Vita3KSession)
        self.session.exe, self.session.started_at = self.folder / "Vita3K.exe", time.time()
        self.session.previous_log, self.session.title_id = None, "VFTE00001"

    def log(self, *lines):
        text = "".join(f"[11:02:44.{number:03d}] {line}\r\r\n" for number, line in enumerate(lines))
        (self.folder / "vita3k.log").write_bytes(text.encode("utf-8"))

    def extracting(self, name):
        return f"|I| [install_archive_content]: Extracting {(self.app / name).as_posix()}"

    def test_a_failed_install_is_recognised(self):
        for line in (f"|E| [install_archive_content]: Failed to extract {self.app.as_posix()}/a: invalid data",
                     "|C| [install_archive_content]: miniz error: x extracting file: sce_sys/param.sfo",
                     "|E| [set_content_path]: param.sfo has no title ID, not installing it",
                     "|C| [install_archive]: miniz error reading archive: not a ZIP",
                     f"|E| [operator ()]: Failed to create {self.app.as_posix()}/data: access denied"):
            with self.subTest(line):
                self.log(self.extracting("a"), line)
                self.assertIn(line.split("]: ", 1)[1], self.session.install_failure())

    def test_other_lines_are_not_a_failed_install(self):
        failed = f"|E| [install_archive_content]: Failed to extract {self.app.as_posix()}/a: invalid data"
        for lines in ((self.extracting("a"),),
                      (failed, self.extracting("b")),  # it went on to the next content
                      ("|E| [install_archive_content]: Rejecting archive entry whose path escapes: ../x",),
                      ("|E| [init]: Failed to create window",),
                      (self.extracting("a"), "|I| [install_archive_content]: A [VFTE00001] installed successfully!")):
            with self.subTest(lines[-1]):
                self.log(*lines)
                self.assertIsNone(self.session.install_failure())

    def test_progress_is_a_new_file_or_a_growing_one(self):
        (self.app / "big").write_bytes(b"x")
        self.log(self.extracting("big"))
        first = self.session.install_progress()
        self.log(self.extracting("big"), "|I| [main]: something else")
        self.assertEqual(self.session.install_progress(), first)
        with (self.app / "big").open("ab") as stream:
            stream.write(b"x" * 100)
        grown = self.session.install_progress()
        self.assertNotEqual(grown, first)
        self.log(self.extracting("big"), self.extracting("next"))
        self.assertNotEqual(self.session.install_progress(), grown)

    def test_a_file_still_being_written_is_seen_to_grow(self):
        writer = ("import sys, time\n"
                  "with open(sys.argv[1], 'wb', buffering=0) as stream:\n"
                  "    for _ in range(600): stream.write(bytes(1 << 16)); time.sleep(0.05)\n")
        process = subprocess.Popen([sys.executable, "-c", writer, str(self.app / "big")])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.log(self.extracting("big"))
        seen, until = set(), monotonic() + 20
        while len(seen) < 3 and monotonic() < until:
            seen.add(self.session.install_progress())
            sleep(0.2)
        self.assertGreaterEqual(len(seen), 3)


class CloseTests(unittest.TestCase):
    def test_a_close_request_that_is_ignored_is_made_again(self):
        asked = []

        class Process:
            killed = False

            def poll(self):
                return None

            def wait(self, seconds):
                if len(asked) < 3 and not self.killed:
                    sleep(seconds)
                    raise subprocess.TimeoutExpired("Vita3K", seconds)

            def kill(self):
                self.killed = True

        session = object.__new__(vita3k_win32.Vita3KSession)
        session.process = Process()
        session.api = mock.Mock()
        session.api.user32.PostMessageW.side_effect = lambda *message: asked.append(message)
        session._windows = lambda: [(1, "Vita3K")]
        session.close(limit=5, again=0.05)
        self.assertEqual((len(asked), session.process.killed), (3, False))


class BoundaryTests(unittest.TestCase):
    def test_inspection_code_cannot_reach_the_emulator_runner(self):
        core = Path(__file__).resolve().parent.parent / "core"
        for path in core.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(from|import)\s+(\.\.|vitaforge\.)emu\b", path)
            self.assertNotRegex(text, r"from\s+(\.\.|vitaforge)\s+import\s+.*\bemu\b", path)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.exe = self.root / "emulator" / "Vita3K.exe"
        self.exe.parent.mkdir()
        self.exe.write_bytes(b"not really")
        environment = mock.patch.dict(os.environ, {
            "VITAFORGE_CONFIG_DIR": str(self.root / "config"), "VITAFORGE_VITA3K": str(self.exe)})
        environment.start()
        self.addCleanup(environment.stop)
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "project", "Emulator")
        self.vpk = make_vpk(self.root / "game.vpk")
        self.store.attach(self.project, "vpk", self.vpk)
        self.steps = self.root / "steps.txt"
        self.steps.write_text(STEPS.replace("wait 1", "wait 0.01"), encoding="utf-8")
        self.out = self.root / "out"
        self.out.mkdir()

    def run_worker(self, session):
        return emulator_worker.run(str(self.project.root), str(self.steps), self.out,
                                   session_type=lambda *_: session)

    def test_run_saves_screenshots_with_the_snapshot(self):
        session = FakeSession(log="[0] |I| [main]: Vita3K v0.2.1 4725-abc\n")
        result = self.run_worker(session)
        self.assertTrue(session.closed)
        self.assertEqual(result["data"]["environment"]["version"], "0.2.1 4725-abc")
        files = {path.name: path.read_bytes() for path in self.out.glob("shot-*.png")}
        service = InspectionService(self.store)
        service.save_snapshot(self.project, result, files)
        folder = self.store.report_paths(self.project, result["id"])["result_json"].parent
        self.assertEqual((folder / "shot-02.png").read_bytes(), files["shot-02.png"])
        self.assertEqual(self.project.reports[-1]["run_outcome"], "Stayed up")
        self.assertEqual(self.store.load_result(self.project, result["id"])["title"], "Emulator test")
        self.assertIn("# VitaForge inspection: Emulator test", (folder / "report.md").read_text(encoding="utf-8"))

    def test_evidence_names_cannot_leave_the_report_folder(self):
        result = self.run_worker(FakeSession())
        with self.assertRaisesRegex(ProjectError, "Evidence"):
            InspectionService(self.store).save_snapshot(self.project, result, {"../x.png": b""})
        self.assertEqual(self.project.reports, [])

    def test_installed_copy_is_compared_with_the_package(self):
        preference = self.root / "vitafs"
        installed = preference / "ux0" / "app" / "VFTE00001" / "eboot.bin"
        installed.parent.mkdir(parents=True)
        installed.write_bytes(b"an older build")
        (self.exe.parent / "config.yml").write_text(f"pref-path: {preference}\n", encoding="utf-8")
        result = self.run_worker(FakeSession())
        self.assertEqual(result["data"]["environment"]["installed_eboot_sha256"],
                         hashlib.sha256(b"an older build").hexdigest())
        self.assertEqual(result["data"]["verdict"], "not-started")

    def test_a_stop_request_closes_the_emulator_and_saves_nothing(self):
        session = FakeSession(ready_after=3)
        first_poll = session.game_ready

        def game_ready():
            (self.out / "stop").write_text("stop", encoding="utf-8")
            return first_poll()

        session.game_ready = game_ready
        with self.assertRaisesRegex(ProjectError, "canceled"):
            self.run_worker(session)
        self.assertEqual((session.closed, session.presses), (True, []))

    def test_a_canceled_stalled_install_says_the_copy_may_be_incomplete(self):
        session = FakeSession(ready_after=10 ** 9)
        session.install_finished = lambda: False
        session.install_activity = lambda: (self.out / "stop").write_text("stop", encoding="utf-8") and 0
        with mock.patch.object(emulator, "INSTALL_STALL_SECONDS", 0.2), \
                self.assertRaisesRegex(ProjectError, "canceled.*incomplete"):
            self.run_worker(session)
        self.assertTrue(session.closed)
        self.assertTrue((self.out / "installing").is_file())

    def test_a_canceled_test_closed_on_request_says_the_copy_may_be_incomplete(self):
        session = FakeSession(ready_after=10 ** 9)
        session.install_finished = lambda: False
        session.install_progress = lambda: 0
        (self.out / "answer").write_text("1 close", encoding="utf-8")

        def install_activity():
            (self.out / "stop").write_text("stop", encoding="utf-8")
            return session.polls

        session.install_activity = install_activity
        with mock.patch.object(emulator, "INSTALL_STALL_SECONDS", 0.2), \
                self.assertRaisesRegex(ProjectError, "canceled.*incomplete"):
            self.run_worker(session)
        self.assertTrue(session.closed)

    def test_an_unreadable_install_is_reported(self):
        result = self.run_worker(FakeSession())  # no eboot.bin anywhere to read
        warnings = [f for f in result["findings"] if f["category"] == "Build not confirmed"]
        self.assertEqual([f["severity"] for f in warnings], ["warning"])
        self.assertIn("could not confirm which build ran", warnings[0]["message"])

    def test_an_installed_title_is_named_before_testing(self):
        preference = self.root / "vitafs"
        preference.mkdir()
        (self.exe.parent / "config.yml").write_text(f"pref-path: {preference}\n", encoding="utf-8")
        self.assertEqual(vita3k_win32.installed_copy(self.exe, "VFTE00001"), (False, ""))
        param = preference / "ux0" / "app" / "VFTE00001" / "sce_sys" / "param.sfo"
        param.parent.mkdir(parents=True)
        with zipfile.ZipFile(make_vpk(self.root / "other.vpk")) as package:
            param.write_bytes(package.read("sce_sys/param.sfo"))
        found, name = vita3k_win32.installed_copy(self.exe, "VFTE00001")
        self.assertTrue(found and name)
        self.assertIn("already installed", emulator.install_notice("VFTE00001", found, name))
        self.assertIsNone(emulator.install_notice("VFTE00001", False, ""))
        param.write_bytes(b"\0PSF" + b"\x01" * 5)  # cut short: still installed, just not named
        self.assertEqual(vita3k_win32.installed_copy(self.exe, "VFTE00001"), (True, ""))
        (self.exe.parent / "config.yml").write_text("\n", encoding="utf-8")
        self.assertIn("could not check", emulator.install_notice("VFTE00001", *vita3k_win32.installed_copy(
            self.exe, "VFTE00001")))

    def test_session_is_closed_when_a_step_fails(self):
        session = FakeSession()
        session.capture = mock.Mock(side_effect=ProjectError("capture failed"))
        with self.assertRaisesRegex(ProjectError, "capture failed"):
            self.run_worker(session)
        self.assertTrue(session.closed)

    def test_keys_come_from_the_emulator_config(self):
        keys = vita3k_win32.key_map({"keyboard-button-cross": "KeyX", "keyboard-button-up": "ArrowUp",
                                     "keyboard-button-circle": "Unbound"})
        self.assertEqual(keys, {"cross": (0x58, False), "up": (0x26, True)})

    @unittest.skipIf(os.name == "nt", "would start a real emulator process")
    def test_job_reports_that_windows_is_needed(self):
        job = EmulatorJob(self.project.root, STEPS, 30)
        until = monotonic() + 30
        with self.assertRaisesRegex(ProjectError, "needs Windows"):
            while monotonic() < until and job.poll() is None:
                sleep(0.02)


if __name__ == "__main__":
    unittest.main()
