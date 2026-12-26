"""The chats with the user's own AI, kept in the project so that nobody pays for the same answer twice."""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

from ..core.projects import Project, atomic_write_text

FOLDER = "ai-answers"
MAX_BYTES = 4 * 1024 * 1024
MAX_CHATS = 200  # the newest that are listed
_ID = re.compile(r"[\w-]{1,80}")


def new_id() -> str:
    return f"chat-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:6]}"


class Answers:
    """Each chat is a list of what the user and the AI said, in turn.

    A turn of the user's has `content`, which is everything that was sent, `typed`, which is their own part of it, and
    `about`, the result that went with it. `left_out` says that the user chose to send only what they typed. Before
    there was a chat page, a file held the questions about one result and was named after it.

    A project has one chat, the one used last. Clearing it starts another file, and the old ones stay as the chat log.
    """

    def __init__(self, project: Project):
        self.folder = project.state_dir / FOLDER
        self._read: dict[Path, tuple] = {}
        self._cleared: set[Path] = set()  # of those that were read

    def load(self, chat: str) -> list[dict]:
        """What was said, or an empty list if there is nothing that can be read."""
        path = self.folder / f"{chat}.json"
        try:
            state = path.lstat()
            stamp = state.st_mtime_ns, state.st_size
            if self._read.get(path, (None,))[0] != stamp:
                self._read[path] = stamp, ([] if path.is_symlink() or state.st_size > MAX_BYTES else self._parse(path))
        except OSError:
            return []
        return [dict(turn) for turn in self._read[path][1]]

    def _parse(self, path: Path) -> list[dict]:
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            said = saved["said"]
            turns = [{"role": role, "content": turn["content"], "cost": turn.get("cost"), "cut": bool(turn.get("cut")),
                      **{key: str(turn[key])[:limit] for key, limit in (("ai", 40), ("about", 80), ("about_words", 300),
                                                                      ("typed", MAX_BYTES)) if turn.get(key)},
                      **({"left_out": True} if turn.get("left_out") else {})}
                     for turn, role in zip(said, ("user", "assistant") * len(said))]
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return []
        (self._cleared.add if saved.get("cleared") else self._cleared.discard)(path)
        good = all(isinstance(turn["content"], str) and isinstance(turn["cost"], (int, float, type(None)))
                   for turn in turns)
        return turns if good and turns and len(turns) % 2 == 0 else []

    def chats(self) -> list[str]:
        """Every chat that can be read, the one used last first."""
        try:
            files = [(path.lstat().st_mtime_ns, path.stem) for path in self.folder.glob("*.json") if _ID.fullmatch(path.stem)]
        except OSError:
            return []
        return [chat for _, chat in sorted(files, reverse=True)[:MAX_CHATS] if self.load(chat)]

    def current(self) -> str | None:
        """The project's chat: the one used last, unless the user cleared it. The others are only in the log."""
        last = next(iter(self.chats()), None)
        return None if last is None or self.folder / f"{last}.json" in self._cleared else last

    def when(self, chat: str) -> float:
        """When something was last said in it."""
        try:
            return (self.folder / f"{chat}.json").lstat().st_mtime
        except OSError:
            return 0

    def about(self, report: str) -> str | None:
        """The newest chat that was sent this result."""
        return next((chat for chat in self.chats() if report in self.results_in(chat)), None)

    def results_in(self, chat: str) -> list[str]:
        """The results the AI was sent in a chat, in order."""
        return [turn["about"] for turn in self.load(chat) if turn.get("about")] or ([chat] if self.load(chat) else [])

    def answered(self) -> set[str]:
        """The results that an AI was asked about."""
        return {report for chat in self.chats() for report in self.results_in(chat)}

    def advice(self, report: str) -> str:
        """The last answer about this result, if no other result came after it in that chat."""
        chat = self.about(report)
        return self.load(chat)[-1]["content"] if chat and self.results_in(chat)[-1] == report else ""

    def save(self, chat: str, said: list[dict], cleared: bool = False) -> None:
        """`cleared` keeps it for the log only."""
        if not self.folder.parent.is_dir():  # saving must not bring back a project that was removed
            raise FileNotFoundError(2, "the project's folder is no longer there")
        atomic_write_text(self.folder / f"{chat}.json",
                          json.dumps({"schema": 2, **({"cleared": True} if cleared else {}), "said": said},
                                     indent=2, ensure_ascii=False) + "\n")
