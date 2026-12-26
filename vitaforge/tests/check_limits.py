"""Check in WSL that a build with an AI's changes can't open the user's files. Asks no AI and costs nothing.

Usage: python3 -B check_limits.py <the VitaForge folder, such as /mnt/c/Users/you/VitaForge>
Makes its own small games and a made-up key in new temporary folders, and removes them. Ends with PASS or FAIL.
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

app = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(app))
sys.dont_write_bytecode = True
from vitaforge.builder import confine, linux_build as builder  # noqa: E402

results = []


def check(name, good, seen=""):
    results.append(good)
    print(f"{'pass' if good else 'FAIL'}  {name}" + (f"  [{str(seen)[:300]}]" if seen else ""), flush=True)


print("kernel", platform.release(), "| Landlock version", confine.version(), "| python", platform.python_version())
check("Landlock is there", confine.version() >= 1)
top = Path(tempfile.mkdtemp(prefix="vitaforge-limits-test-", dir=Path.home()))
try:
    key = top / "private" / "made-up-key"
    key.parent.mkdir()
    key.write_text("MADEUPSECRET\n")
    game = top / "game"
    game.mkdir()
    (game / "main.c").write_text("int main(void) { return 0; }\n")

    def build(name, code):
        changes, out = top / f"{name}-changes", top / f"{name}-out"
        changes.mkdir()
        out.mkdir()
        (changes / "main.c").write_text(code)
        porter = sys.stdout
        sys.stdout = open(os.devnull, "w")
        try:
            outcome = builder.run(game, out, None, True, changes=changes)
        finally:
            sys.stdout.close()
            sys.stdout = porter
        said = json.dumps(outcome) + "".join(path.read_text("latin-1") for path in out.rglob("*") if path.is_file())
        return outcome, said

    outcome, _ = build("ordinary", "int answer = 42;\nint main(void) { return answer; }\n")
    check("an ordinary change builds a package", outcome["ok"], outcome.get("ai_stopped") or outcome["errors"][:1])
    for name, code in (("include", f'#include "{key}"\nint main(void) {{ return 0; }}\n'),
                       ("line", f'#line 1 "{key}"\nint main(void) {{ return missing; }}\n'),
                       ("assembly", f'__asm__(".incbin \\"{key}\\"");\nint main(void) {{ return 0; }}\n')):
        outcome, said = build(name, code)
        check(f"{name}: the made-up key was refused, the AI would be stopped, and nothing of it was kept",
              not outcome["ok"] and str(key) in (outcome.get("ai_stopped") or "") and "MADEUPSECRET" not in said,
              outcome.get("ai_stopped") or outcome["errors"][:1])

    box = top / "box"
    box.mkdir()

    def inside(*command):
        code = ("import os, sys; from vitaforge.builder import confine; confine.restrict([], [sys.argv[1]]); "
                "os.chdir(sys.argv[1]); os.execv(sys.argv[2], sys.argv[2:])")
        try:
            done = subprocess.run([sys.executable, "-B", "-c", code, str(box), *command], capture_output=True, text=True,
                                  errors="replace", cwd=app, env=confine.clean_environment(str(box)), timeout=30,
                                  stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return done

    control = inside("/usr/bin/env", "echo", "works")
    check("a Linux program still runs inside the limits", bool(control) and control.stdout == "works\n",
          control and control.stderr[-200:])
    windows = Path("/mnt/c/Windows")
    if (windows / "win.ini").is_file():
        done = inside("/usr/bin/cat", str(windows / "win.ini"))
        check("files on the Windows drive are refused", bool(done) and done.returncode != 0 and not done.stdout,
              done and done.stderr.strip())
        shutil.copyfile(windows / "System32" / "cmd.exe", box / "probe.exe")
        (box / "probe.exe").chmod(0o700)
        try:
            usual = subprocess.run([str(box / "probe.exe"), "/c", "echo reached"], capture_output=True, text=True,
                                   errors="replace", stdin=subprocess.DEVNULL, timeout=30, cwd=windows).stdout
        except (OSError, subprocess.TimeoutExpired) as exc:
            usual = str(exc)
        print("      a copy of cmd.exe outside the limits:",
              "runs" if "reached" in usual else "does not run, so the next line proves nothing", flush=True)
        done = inside(str(box / "probe.exe"), "/c", "echo reached")
        check("a Windows program can't be started from inside the limits", bool(done) and "reached" not in done.stdout,
              done.stderr.strip() if done else "it hung")
    else:
        print("      not in WSL, so the Windows checks were left out")
    check("the made-up key is unchanged", key.read_text() == "MADEUPSECRET\n")
finally:
    shutil.rmtree(top, ignore_errors=True)
print("PASS" if all(results) else "FAIL", f"({sum(results)} of {len(results)} checks)")
sys.exit(not all(results))
