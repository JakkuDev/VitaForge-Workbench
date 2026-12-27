"""What every AI service has in common: one request for each press of a button, and never another by itself.

A service is one way to pay for an AI. Each says how it is asked and how its answer is read; the limits, the errors in
plain words and the care taken with the key are the same for all.
"""
from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from threading import Event

PRICES_CHECKED = "25 December 2026"
MAX_ANSWER_TOKENS = 16_000  # what it thinks counts too
MAX_QUESTION = 200_000  # characters, with everything said before
ANSWER_SECONDS = 300
MAX_LINE = 1024 * 1024
MAX_REPLY = 16 * 1024 * 1024
KEY = re.compile(r"[\x21-\x7e]{8,400}")


class AiError(Exception):
    """Something the user can be told in plain words. It never holds the key or the service's own reply."""


class Stopped(Exception):
    """The user stopped waiting."""


class Refused(Exception):
    """The service sent back an error. Its words are for finding the cause only, and are never shown."""

    def __init__(self, status: int, code: str = "", words: str = ""):
        super().__init__(status, code)
        self.status, self.code, self.words = status, code, words


@dataclass
class Answer:
    text: str
    cost: float | None  # US dollars, or None if it is not paid for by the question or the service did not say
    cut: bool = False  # it ended before it was finished


@dataclass
class Reading:
    """What has been read of an answer so far."""
    text: list[str] = field(default_factory=list)
    done: bool = False  # nothing more will come
    whole: bool = False  # it ended because it was finished
    ran_out: bool = False  # it ended because it reached the longest answer allowed
    declined: bool = False
    tokens_in: int | None = None
    tokens_out: int | None = None


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_named):
        return None  # following one would hand the key to another address


def send(url: str, secret: dict[str, str] | None = None, body: dict | None = None, form: dict | None = None,
         headers: dict[str, str] | None = None, timeout: float = 30):
    """One request. `secret` holds headers that must not reach another address. Raises Refused, or OSError."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    kind = "application/json"
    if form is not None:
        data, kind = urllib.parse.urlencode(form).encode("ascii"), "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data, {"Content-Type": kind, "Accept": "application/json",
                                                 "User-Agent": "VitaForge", **(headers or {})})
    for name, value in (secret or {}).items():
        request.add_unredirected_header(name, value)
    try:
        return urllib.request.build_opener(_NoRedirects).open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        with exc:
            raise Refused(exc.code, *_reason(exc)) from None


def _reason(reply) -> tuple[str, str]:
    try:
        error = json.loads(reply.read(64 * 1024))["error"]
        if isinstance(error, str):
            return error, ""
        return str(error.get("code") or error.get("type") or ""), str(error.get("message") or "")
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError):
        return "", ""


def read_json(reply) -> dict:
    """A short reply. Raises ValueError if it is not an object, or OSError."""
    with reply:
        try:
            data = json.loads(reply.read(MAX_LINE))
        except http.client.HTTPException as exc:
            raise OSError("the connection was lost") from exc
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


def clean_key(text: str) -> str:
    """The key as pasted, or an error in words if it cannot be one."""
    key = text.strip()
    if not KEY.fullmatch(key):
        raise AiError("That does not look like a key. Copy the whole key, which is one long word, and paste it here.")
    return key


class Service:
    """A service that is used with a key. `store` is where that key is kept: see keys.py."""

    id = name = company = url = key_page = model = ""
    website = ""  # where credit is added, in words
    input_price = output_price = 0.0  # US dollars for a million tokens
    usual_cost = ""
    notice = ""  # what the user should know about the company
    signs_in = False  # with the browser instead of a key
    usage_page = ""
    silence_seconds = 60

    # ------------------------------------------------------------------ what each service does its own way

    def _headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"}

    def _question(self, messages: list[dict], store) -> tuple[str, dict]:
        """The address to ask, and what to send there."""
        raise NotImplementedError

    def _read(self, part: dict, reading: Reading) -> None:
        """Take in one part of the answer. Can raise Refused, if the service gives up half-way."""
        raise NotImplementedError

    def check_key(self, key: str) -> str:
        """Find out, for free, if a key works. Returns something to tell the user."""
        raise NotImplementedError

    # ------------------------------------------------------------------ the account

    def is_connected(self, saved: str) -> bool:
        return bool(saved)

    def _secret(self, store) -> str:
        if not (key := store.load()):
            raise AiError(f"Your {self.company} key is no longer saved. Connect it again.")
        return clean_key(key)

    def connect(self, pasted: str, _store, _stop: Event) -> tuple[str, str]:
        """Check a new key. Returns what to save, and something to tell the user."""
        key = clean_key(pasted)
        return key, self.check_key(key)

    def disconnect(self, store) -> str:
        """Forget the key. Returns something the user should know, if anything."""
        store.delete()
        return ""

    def problem(self, refused: Refused) -> str:
        """What went wrong, in plain words."""
        who, status = self.company, refused.status
        if status in (400, 422):
            return f"{who} could not read the question. This looks like a fault in VitaForge."
        if status == 401:
            return f"{who} did not accept the key. Check that you copied all of it, or make a new one."
        if status == 402:
            return f"Your {who} account has no credit left. Add some on {self.website}, then try again."
        if status == 403:
            return f"{who} does not let this key ask questions. Make a new one on {self.website}, with every permission left on."
        if status == 404:
            return f"{who} no longer has the AI that VitaForge asks for, or your account cannot use it."
        if status == 413:
            return "This is too long to send. Make it shorter, or clear the chat."
        if status == 429:
            return f"{who} says too many questions came at once. Wait a minute, then try again."
        if status in (503, 529):
            return f"{who} is too busy just now. Try again in a few minutes."
        if status >= 500:
            return f"{who} has a problem at its end. Try again later."
        return f"{who} sent back an error VitaForge does not know ({status})."

    def _get(self, path: str, key: str) -> dict:
        """A free look at the account, with every way it can fail put into words."""
        try:
            return read_json(send(self.url + path, self._headers(key)))
        except Refused as exc:
            raise AiError(self.problem(exc)) from None
        except (OSError, http.client.HTTPException):
            raise AiError(self._unreachable()) from None
        except ValueError:
            raise AiError(f"{self.company}'s reply made no sense, so VitaForge could not check the key.") from None

    def _unreachable(self) -> str:
        return f"Could not reach {self.company}. Check your internet connection, then try again."

    # ------------------------------------------------------------------ the question

    def most_it_can_cost(self, messages: list[dict]) -> float:
        """The most one answer can cost, in US dollars. English is about one token for three characters."""
        characters = sum(len(message["content"]) for message in messages)
        return (characters / 2 * self.input_price + MAX_ANSWER_TOKENS * self.output_price) / 1_000_000

    def cost_note(self, messages: list[dict]) -> str:
        most = -int(-self.most_it_can_cost(messages) * 100 // 1)
        return (f"Usually {self.usual_cost} of your {self.company} credit, and at most about {most} cents. "
                f"Prices checked {PRICES_CHECKED}.")

    def brief_cost(self, messages: list[dict]) -> str:
        """The same in a few words, for beside a chat."""
        most = -int(-self.most_it_can_cost(messages) * 100 // 1)
        return f"Usually {self.usual_cost} a message, at most about {most}."

    def _cost(self, reading: Reading) -> float | None:
        if reading.tokens_in is None or reading.tokens_out is None:
            return None
        return (reading.tokens_in * self.input_price + reading.tokens_out * self.output_price) / 1_000_000

    def _check_private(self, secret: str, messages: list[dict]) -> None:
        if any(secret in message["content"] for message in messages):
            raise AiError(f"Your {self.company} key is in that text. Take it out first, so that it stays private.")

    def ask(self, store, messages: list[dict], on_text=lambda _text: None, stop: Event | None = None,
            on_send=lambda: None) -> Answer:
        """Send the conversation and return the answer. `on_text` is given the answer so far as it arrives, and
        `on_send` is called once nothing stands in the way of sending."""
        if sum(len(message["content"]) for message in messages) > MAX_QUESTION:
            raise AiError("This is too long to send. Make it shorter, or clear the chat.")
        secret = self._secret(store)
        self._check_private(secret, messages)
        url, body = self._question(messages, store)
        if stop is not None and stop.is_set():
            raise Stopped  # getting the secret can take a while
        on_send()
        reading, received, until = Reading(), 0, time.monotonic() + ANSWER_SECONDS
        try:
            reply = send(url, self._headers(secret), body, headers={"Accept": "text/event-stream"},
                         timeout=self.silence_seconds)
        except Refused as exc:
            raise AiError(self.problem(exc)) from None
        except (OSError, http.client.HTTPException):
            raise AiError(self._unreachable()) from None
        try:
            with reply:
                while not reading.done:
                    line = reply.readline(MAX_LINE)
                    received += len(line)
                    if stop is not None and stop.is_set():
                        raise Stopped
                    if time.monotonic() > until or received > MAX_REPLY:
                        if reading.text:
                            break  # what has come may already be paid for
                        raise AiError(f"{self.name} took too long to answer, so VitaForge stopped waiting.")
                    if not line or line.strip() == b"data: [DONE]":
                        break
                    if not line.startswith(b"data:"):
                        continue  # a blank line, or a sign that it is still working
                    before = len(reading.text)
                    self._read(json.loads(line[5:]), reading)
                    if len(reading.text) > before:
                        on_text("".join(reading.text))
        except Refused as exc:
            if not reading.text:
                raise AiError(self.problem(exc)) from None
        except (OSError, http.client.HTTPException):
            if not reading.text:
                raise AiError(f"The connection to {self.company} was lost before it answered. Try again.") from None
        except (ValueError, AttributeError, TypeError, KeyError):
            if not reading.text:  # otherwise the connection was most likely lost in the middle of a line
                raise AiError(f"{self.name}'s reply made no sense, so VitaForge could not read it.") from None
        if reading.declined:
            raise AiError(f"{self.name} declined to answer this. Try asking it in another way.")
        answer = "".join(reading.text).strip()
        if not answer:
            raise AiError(f"{self.name} spent the whole answer thinking and wrote nothing. Try again, or ask something shorter."
                          if reading.ran_out else f"{self.name} sent back an empty answer. Try again.")
        return Answer(answer, self._cost(reading), cut=not reading.whole)
