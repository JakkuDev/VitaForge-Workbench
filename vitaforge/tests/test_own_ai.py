"""The user's own AI: what is sent and when, where the key goes, and what happens when it goes wrong. Each service
is played by a small server on this PC, so nothing here costs anything or needs the internet."""
import base64
import functools
import gc
import hashlib
import json
import os
import random
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from vitaforge.ai import chatgpt_login, keys, service as services
from vitaforge.ai.accounts import CHATGPT, CLAUDE, DEEPSEEK, OPENAI, Accounts
from vitaforge.ai.answers import Answers
from vitaforge.ai.service import AiError, Stopped
from vitaforge.core import removal
from vitaforge.core.projects import ProjectStore, Workspace
from vitaforge.core.service import InspectionService, artifact_metadata
from vitaforge.tests.helpers import make_source
from vitaforge.tests.test_ask_ai import build, error

try:
    import tkinter as tk
    from vitaforge.ui import app as app_module
    from vitaforge.ui import ask_ai as ui
    from vitaforge.ui import chat as chat_module
except ImportError:
    tk = None

KEY = "sk-test-0123456789"
CREDIT = {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "19.5"}]}
ASKED = [{"role": "user", "content": "Why?"}]


def setUpModule():
    """Python must not clear away an earlier test's window while one of the threads here is running. No main loop is
    running to take its pictures back, so each would hold that thread up for a second, or end the whole run."""
    gc.collect()
    gc.disable()
    unittest.addModuleCleanup(gc.enable)
    unittest.addModuleCleanup(gc.collect)


def stream(*pieces, reason="stop", usage=(1000, 2000), done=True):
    parts = [{"choices": [{"delta": {"reasoning_content": "hmm"}, "finish_reason": None}]}]
    parts += [{"choices": [{"delta": {"content": piece}, "finish_reason": None}]} for piece in pieces]
    if done:
        parts += [{"choices": [{"delta": {}, "finish_reason": reason}]},
                  {"choices": [], "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}]
    lines = [": keep-alive", ""] + [f"data: {json.dumps(part)}\n" for part in parts]
    return "\n".join(lines + (["data: [DONE]", ""] if done else [""])).encode()


def events(*parts):
    return "".join(f"event: {part['type']}\ndata: {json.dumps(part)}\n\n" for part in parts).encode()


def claude_stream(*pieces, reason="end_turn", done=True):
    return events(
        {"type": "message_start", "message": {"usage": {"input_tokens": 1000, "output_tokens": 1}}}, {"type": "ping"},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "x"}},
        *({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": piece}} for piece in pieces),
        *([{"type": "message_delta", "delta": {"stop_reason": reason}, "usage": {"output_tokens": 2000}},
           {"type": "message_stop"}] if done else []))


def openai_stream(*pieces, end="completed", reason=None, done=True):
    return events(
        {"type": "response.created", "response": {"status": "in_progress", "usage": None}},
        *({"type": "response.output_text.delta", "delta": piece} for piece in pieces),
        *([{"type": f"response.{end}", "response": {
            "usage": {"input_tokens": 1000, "output_tokens": 2000}, "incomplete_details": reason and {"reason": reason}}}]
          if done else []))


def key_store(key=KEY):
    store = keys.SessionKeys()
    store.save(key)
    return store


@contextmanager
def pretend(reply=b"", status=200, headers=(), hold=None, service=DEEPSEEK):
    """A stand-in for a service that always replies the same. Yields the requests it was sent."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen.append((self.path, dict(self.headers), json.loads(body) if body else None))
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            try:
                if hold:
                    while not hold.wait(.02):
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                self.wfile.write(reply)
            except OSError:
                pass  # the other side stopped listening
        do_GET = do_POST = answer

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
    try:
        with mock.patch.object(service, "url", f"http://127.0.0.1:{server.server_port}"), \
                mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}):
            yield seen
    finally:
        if hold:
            hold.set()
        server.shutdown()
        server.server_close()


class ServiceTests(unittest.TestCase):
    def test_one_question_is_one_request_with_only_what_was_given(self):
        heard = []
        with pretend(stream("Because ", "it is.")) as seen:
            answer = DEEPSEEK.ask(key_store(), ASKED, heard.append)
        self.assertEqual((answer.text, answer.cut), ("Because it is.", False))
        self.assertAlmostEqual(answer.cost, (1000 * .30 + 2000 * 1.20) / 1e6)
        self.assertEqual(heard, ["Because ", "Because it is."])
        self.assertEqual(len(seen), 1)
        path, headers, body = seen[0]
        self.assertEqual((path, headers["Authorization"]), ("/chat/completions", f"Bearer {KEY}"))
        self.assertEqual((body["messages"], body["max_tokens"]), (ASKED, services.MAX_ANSWER_TOKENS))
        self.assertNotIn(KEY, json.dumps(body))

    def test_an_answer_that_ends_early_says_so(self):
        for reply in (stream("Half", reason="length"), stream("Half", done=False)):
            with pretend(reply):
                self.assertTrue(DEEPSEEK.ask(key_store(), ASKED).cut)

    def test_what_has_come_is_kept_when_the_rest_never_does(self):
        with pretend(stream("Half", done=False) + b'data: {"choices": [{"del'):
            answer = DEEPSEEK.ask(key_store(), ASKED)
        self.assertEqual((answer.text, answer.cut), ("Half", True))
        heard = []
        clock = SimpleNamespace(monotonic=lambda: 9999 if heard else 0)  # time is up once something has come
        with pretend(stream("Half", " more")), mock.patch.object(services, "time", clock):
            answer = DEEPSEEK.ask(key_store(), ASKED, heard.append)
        self.assertEqual((answer.text, answer.cut), ("Half", True))

    def test_problems_are_explained_without_trying_again_or_repeating_the_reply(self):
        for status, words in ((401, "did not accept the key"), (402, "no credit"), (429, "too many"), (503, "too busy"),
                              (418, "418")):
            with self.subTest(status), pretend(f"bad key {KEY}".encode(), status) as seen:
                with self.assertRaises(AiError) as caught:
                    DEEPSEEK.ask(key_store(), ASKED)
                self.assertIn(words, str(caught.exception))
                self.assertNotIn(KEY, str(caught.exception))
                self.assertEqual(len(seen), 1)

    def test_replies_that_are_no_answer(self):
        for reply, words in ((stream(), "empty"), (stream(reason="length"), "thinking"), (b"", "empty"),
                             (b"data: nonsense\n", "no sense"), (b"data: []\n", "no sense")):
            with self.subTest(words), pretend(reply), self.assertRaisesRegex(AiError, words):
                DEEPSEEK.ask(key_store(), ASKED)

    def test_no_connection(self):
        with pretend():
            pass
        with mock.patch.object(DEEPSEEK, "url", "http://127.0.0.1:9"), \
                mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}), \
                self.assertRaisesRegex(AiError, "Could not reach"):
            DEEPSEEK.ask(key_store(), ASKED)

    def test_the_key_is_not_handed_to_another_address(self):
        with pretend() as elsewhere:
            other = DEEPSEEK.url
            with pretend(status=302, headers=[("Location", other)]), self.assertRaises(AiError):
                DEEPSEEK.check_key(KEY)
        self.assertEqual(elsewhere, [])

    def test_what_is_refused_before_anything_is_sent(self):
        with pretend() as seen:
            for key, text in ((KEY, f"my key is {KEY}"), (KEY, "x" * (services.MAX_QUESTION + 1)), ("two words", "Why?"),
                              ("sk-line\r\nX-Other: 1", "Why?"), ("", "Why?")):
                with self.assertRaises(AiError):
                    DEEPSEEK.ask(key_store(key), [{"role": "user", "content": text}])
        self.assertEqual(seen, [])

    def test_stopping_and_the_time_limit_end_the_wait(self):
        stop = threading.Event()
        stop.set()
        with pretend(hold=threading.Event()), self.assertRaises(Stopped):
            DEEPSEEK.ask(key_store(), ASKED, stop=stop)
        with pretend(hold=threading.Event()), mock.patch.object(services, "ANSWER_SECONDS", 0), \
                self.assertRaisesRegex(AiError, "too long"):
            DEEPSEEK.ask(key_store(), ASKED)

    def test_checking_a_key_asks_only_for_the_credit(self):
        with pretend(json.dumps(CREDIT).encode()) as seen:
            self.assertEqual(DEEPSEEK.connect(f" {KEY}\n", None, threading.Event()), (KEY, "Credit left: $19.50."))
        self.assertEqual([(path, body) for path, _, body in seen], [("/user/balance", None)])
        with pretend(json.dumps({**CREDIT, "is_available": False}).encode()):
            self.assertIn("not enough", DEEPSEEK.check_key(KEY))
        for reply in (b"", b"[]", b"{}"):
            with pretend(reply), self.assertRaises(AiError):
                DEEPSEEK.check_key(KEY)

    def test_the_most_it_can_cost_covers_a_full_length_answer(self):
        most = DEEPSEEK.most_it_can_cost([{"content": "x" * 6000}])
        self.assertGreaterEqual(most, (3000 * DEEPSEEK.input_price + services.MAX_ANSWER_TOKENS * DEEPSEEK.output_price) / 1e6)
        self.assertLess(most, .03)


class OtherServiceTests(unittest.TestCase):
    def test_what_each_is_sent(self):
        for service, path, header, reply, limit in (
                (CLAUDE, "/v1/messages", ("X-Api-Key", KEY), claude_stream("Because ", "it is."), "max_tokens"),
                (OPENAI, "/responses", ("Authorization", f"Bearer {KEY}"), openai_stream("Because ", "it is."), "max_output_tokens")):
            with self.subTest(service.id), pretend(reply, service=service) as seen:
                answer = service.ask(key_store(), ASKED)
                self.assertEqual((answer.text, answer.cut), ("Because it is.", False))
                self.assertAlmostEqual(answer.cost, (1000 * service.input_price + 2000 * service.output_price) / 1e6)
                (sent_to, headers, body), = seen
                self.assertEqual((sent_to, headers[header[0]]), (path, header[1]))
                self.assertEqual((body["model"], body[limit]), (service.model, services.MAX_ANSWER_TOKENS))
                self.assertEqual(body.get("messages") or body.get("input"), ASKED)
                self.assertNotIn(KEY, json.dumps(body))
        self.assertIs(body["store"], False)

    def test_answers_that_end_badly(self):
        overloaded = events({"type": "error", "error": {"type": "overloaded_error", "message": "secret"}})
        failed = events({"type": "response.failed", "response": {"error": {"code": "insufficient_quota", "message": "secret"}}})
        for service, reply, words in (
                (CLAUDE, claude_stream("Half", reason="refusal"), "declined"), (CLAUDE, overloaded, "too busy"),
                (CLAUDE, claude_stream(reason="max_tokens"), "thinking"), (CLAUDE, events({"type": "message_delta"}), "no sense"),
                (OPENAI, failed, "no credit"), (OPENAI, openai_stream(end="incomplete", reason="max_output_tokens"), "thinking"),
                (OPENAI, openai_stream("Half", end="incomplete", reason="content_filter"), "declined"),
                (OPENAI, events({"type": "error", "code": "server_error"}), "problem at its end")):
            with self.subTest(service.id, words=words), pretend(reply, service=service) as seen:
                with self.assertRaisesRegex(AiError, words) as caught:
                    service.ask(key_store(), ASKED)
                self.assertNotIn("secret", str(caught.exception))
                self.assertEqual(len(seen), 1)
        for service, reply in ((CLAUDE, claude_stream("Half", reason="max_tokens")), (CLAUDE, claude_stream("Half", done=False)),
                               (CLAUDE, claude_stream("Half", done=False) + overloaded), (OPENAI, openai_stream("Half", done=False)),
                               (OPENAI, openai_stream("Half", end="incomplete", reason="max_output_tokens"))):
            with pretend(reply, service=service):
                answer = service.ask(key_store(), ASKED)
                self.assertEqual((answer.text, answer.cut), ("Half", True))

    def test_having_no_credit_is_told_apart_from_other_errors(self):
        for service, status, error_, words in (
                (OPENAI, 429, {"code": "insufficient_quota"}, "no credit"), (OPENAI, 429, {"code": "rate_limit_exceeded"}, "too many"),
                (CLAUDE, 400, {"type": "invalid_request_error", "message": "Your credit balance is too low"}, "no credit"),
                (CLAUDE, 400, {"type": "invalid_request_error", "message": "other"}, "fault in VitaForge"),
                (CLAUDE, 529, {"type": "overloaded_error"}, "too busy")):
            with self.subTest(words), pretend(json.dumps({"error": error_}).encode(), status, service=service), \
                    self.assertRaisesRegex(AiError, words):
                service.ask(key_store(), ASKED)

    def test_checking_a_key_costs_nothing(self):
        for service, path in ((CLAUDE, "/v1/models"), (OPENAI, "/models")):
            with pretend(b'{"data": []}', service=service) as seen:
                self.assertIn("The key works", service.check_key(KEY))
            self.assertEqual([(sent_to, body) for sent_to, _, body in seen], [(path, None)])
            with pretend(status=401, service=service), self.assertRaisesRegex(AiError, "did not accept the key"):
                service.check_key(KEY)


def _prime(bits):
    while True:
        number = random.getrandbits(bits) | 1 | 3 << bits - 2
        if number % 65537 != 1 and all(pow(base, number - 1, number) == 1 for base in (2, 3, 5, 7)):
            return number


@functools.lru_cache
def _signing_key():
    first, second = _prime(1024), _prime(1024)
    return first * second, pow(65537, -1, (first - 1) * (second - 1))


class PretendOpenAI:
    """OpenAI's sign-in, its list of AIs, and a browser whose user says yes. Refresh tokens work once, as the real ones do."""

    def __init__(self):
        self.modulus, self.secret = _signing_key()
        self.seen, self.turn, self.codes, self.claims, self.token = [], 0, {}, {}, {}
        self.answer = lambda asked: {"code": "the-code", "state": asked["state"], "client_id": "oaiapp_one"}
        self.replies = {"/responses": (200, openai_stream("Because."))}

    @staticmethod
    def coded(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    def identity(self):
        claims = {"iss": chatgpt_login.ISSUER, "aud": "oaiapp_one", "sub": "user-1", "email": "sam@example.com",
                  "exp": time.time() + 600, "nonce": self.asked["nonce"], **self.claims}
        signed = ".".join(self.coded(json.dumps(part).encode()) for part in ({"alg": "RS256", "kid": "k"}, claims))
        padded = (b"\0\1" + b"\xff" * 202 + b"\0" + bytes.fromhex("3031300d060960864801650304020105000420")
                  + hashlib.sha256(signed.encode()).digest())
        return signed + "." + self.coded(pow(int.from_bytes(padded, "big"), self.secret, self.modulus).to_bytes(256, "big"))

    def reply(self, path, body):
        if path in self.replies:
            return self.replies[path]
        if path == "/jwks":
            return 200, json.dumps({"keys": [{"kid": "k", "kty": "RSA", "e": "AQAB", "n": self.coded(
                self.modulus.to_bytes(256, "big"))}]}).encode()
        if path == "/models":
            return 200, json.dumps({"models": [{"slug": "hidden", "visibility": "hide"},
                                               {"slug": "gpt-first", "visibility": "list"}]}).encode()
        if path == "/revoke":
            return 200, b""
        form = dict(urllib.parse.parse_qsl(body.decode()))
        if form["grant_type"] == "refresh_token" and form["refresh_token"] != f"refresh-{self.turn}":
            return 400, b'{"error": "refresh_token_reused"}'
        self.turn += 1
        return 200, json.dumps({"access_token": f"pass-{self.turn}", "refresh_token": f"refresh-{self.turn}", "expires_in": 3600,
                                "scope": chatgpt_login.SCOPE, "id_token": self.identity(), **self.token}).encode()

    def browser(self, url):
        self.asked = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.asked_at = url.split("?")[0]

        def visit(answer):
            try:
                urllib.request.urlopen(f"{self.asked['redirect_uri']}?{urllib.parse.urlencode(answer)}", timeout=5).close()
            except urllib.error.HTTPError as exc:
                exc.close()
        answer = self.answer(self.asked)
        if answer:
            threading.Thread(target=visit, args=(answer,), daemon=True).start()
        return True

    @contextmanager
    def running(self):
        world = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                world.seen.append((self.path, self.headers.get("Authorization"), body))
                status, reply = world.reply(self.path, body)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(reply)
            do_GET = do_POST = answer

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with mock.patch.multiple(chatgpt_login, TOKEN=base + "/token", REVOKE=base + "/revoke", SIGNING_KEYS=base + "/jwks"), \
                    mock.patch.object(CHATGPT, "url", base), mock.patch.multiple(CHATGPT, _pass=("", "", 0.0), _unsaved=("", "")), \
                    mock.patch.object(chatgpt_login.webbrowser, "open", self.browser), \
                    mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}):
                yield self
        finally:
            server.shutdown()
            server.server_close()

    def paths(self):
        return [path for path, _, _ in self.seen]


class ChatGptPlanTests(unittest.TestCase):
    def setUp(self):
        self.store = keys.SessionKeys()
        self.world = PretendOpenAI()
        running = self.world.running()
        running.__enter__()
        self.addCleanup(running.__exit__, None, None, None)

    def connect(self):
        saved, news = CHATGPT.connect("", self.store, threading.Event())
        self.store.save(saved)
        return news

    def test_signing_in_asks_for_the_plan_and_keeps_only_what_is_needed(self):
        self.assertEqual(self.connect(), "Signed in as sam@example.com.")
        asked = self.world.asked
        self.assertEqual(self.world.asked_at, "https://auth.openai.com/api/accounts/authorize")
        self.assertEqual((asked["client_id"], asked["agent_name_hint"], asked["code_challenge_method"]),
                         ("dynamic_agent_client", "VitaForge", "S256"))
        self.assertRegex(asked["redirect_uri"], r"^http://127\.0\.0\.1:\d+/auth/callback$")
        self.assertRegex(asked["ext_agent_host_id"], r"^urn:uuid:[0-9a-f-]{36}$")
        form = dict(urllib.parse.parse_qsl(self.world.seen[0][2].decode()))
        self.assertEqual((form["client_id"], form["code"], form["redirect_uri"]), ("oaiapp_one", "the-code", asked["redirect_uri"]))
        self.assertEqual(asked["code_challenge"], self.world.coded(hashlib.sha256(form["code_verifier"].encode()).digest()))
        self.assertTrue(CHATGPT.is_connected(self.store.load()))
        self.assertNotIn("pass-1", self.store.load())
        self.assertLess(len(self.store.load()), 2000)  # Windows takes 2,560 bytes

    def test_a_question_uses_the_plan(self):
        self.connect()
        self.world.seen.clear()
        answer = CHATGPT.ask(self.store, ASKED)
        self.assertEqual((answer.text, answer.cost, answer.cut), ("Because.", None, False))
        (path, secret, body), = self.world.seen
        self.assertEqual((path, secret), ("/responses", "Bearer pass-1"))
        self.assertEqual(json.loads(body), {"model": "gpt-first", "input": ASKED, "stream": True, "store": False})

    def test_an_old_pass_is_renewed_and_the_new_refresh_token_kept(self):
        self.connect()
        host = json.loads(self.store.load())["host"]
        for turn in (2, 3):  # as if VitaForge had been closed in between
            CHATGPT._pass = ("", "", 0.0)
            CHATGPT.ask(self.store, ASKED)
            self.assertEqual(self.world.seen[-1][1], f"Bearer pass-{turn}")
            self.assertEqual(json.loads(self.store.load())["refresh"], f"refresh-{turn}")
        self.world.turn = 9  # ended from ChatGPT's settings
        CHATGPT._pass = ("", "", 0.0)
        with self.assertRaisesRegex(AiError, "sign in again"):
            CHATGPT.ask(self.store, ASKED)
        self.assertFalse(CHATGPT.is_connected(self.store.load()))
        self.connect()
        self.assertEqual((self.world.asked["client_id"], self.world.asked["ext_agent_host_id"]), ("oaiapp_one", host))
        self.assertNotIn("agent_name_hint", self.world.asked)

    def test_a_renewal_that_fails_for_now_keeps_the_sign_in(self):
        self.connect()
        saved = self.store.load()
        CHATGPT._pass = ("", "", 0.0)
        self.world.replies["/token"] = 503, b""
        with self.assertRaisesRegex(AiError, "at its end"):
            CHATGPT.ask(self.store, ASKED)
        self.assertEqual(self.store.load(), saved)

    def test_a_renewal_that_cannot_be_saved_still_works_until_vitaforge_closes(self):
        self.connect()
        for turn in (2, 3):
            CHATGPT._pass = ("", "", 0.0)
            with mock.patch.object(self.store, "save", side_effect=OSError(5, "Access is denied")):
                self.assertEqual(CHATGPT.ask(self.store, ASKED).text, "Because.")
            self.assertEqual(self.world.seen[-1][1], f"Bearer pass-{turn}")
        self.assertEqual(json.loads(self.store.load())["refresh"], "refresh-1")
        CHATGPT._pass = ("", "", 0.0)
        CHATGPT.ask(self.store, ASKED)
        self.assertEqual(json.loads(self.store.load())["refresh"], "refresh-4")

    def test_stopping_while_the_sign_in_is_renewed_sends_no_question(self):
        self.connect()
        self.world.seen.clear()
        CHATGPT._pass = ("", "", 0.0)
        stop, renew = threading.Event(), chatgpt_login.renew
        with mock.patch.object(chatgpt_login, "renew", lambda record: stop.set() or renew(record)), self.assertRaises(Stopped):
            CHATGPT.ask(self.store, ASKED, stop=stop)
        self.assertEqual(self.world.paths(), ["/token"])
        self.assertEqual(json.loads(self.store.load())["refresh"], "refresh-2")

    def test_sign_ins_that_are_not_believed(self):
        for name, change in (("signature", {"modulus": self.world.modulus + 2}), ("app", {"claims": {"aud": "other"}}),
                             ("sign-in", {"claims": {"nonce": "old"}}), ("issuer", {"claims": {"iss": "https://example.com"}}),
                             ("time", {"claims": {"exp": time.time() - 999}}), ("identity", {"token": {"id_token": "x"}})):
            with self.subTest(name), mock.patch.multiple(self.world, **change), self.assertRaisesRegex(AiError, "no sense"):
                self.connect()
            self.assertFalse(CHATGPT.is_connected(self.store.load()))
        with mock.patch.object(self.world, "token", {"scope": "openid"}), self.assertRaisesRegex(AiError, "Plus or Pro"):
            self.connect()

    def test_ways_the_browser_can_come_back(self):
        with mock.patch.object(self.world, "answer", lambda asked: {"state": asked["state"], "error": "access_denied"}), \
                self.assertRaisesRegex(AiError, "cancelled"):
            self.connect()
        self.assertEqual(self.world.paths(), [])
        with mock.patch.object(self.world, "answer", lambda _asked: {"state": "forged", "code": "x", "client_id": "y"}), \
                mock.patch.object(chatgpt_login, "SIGN_IN_SECONDS", 1), self.assertRaisesRegex(AiError, "in time"):
            self.connect()
        self.assertEqual(self.world.paths(), [])
        stop = threading.Event()
        stop.set()
        with mock.patch.object(self.world, "answer", lambda _asked: None), self.assertRaises(Stopped):
            CHATGPT.connect("", self.store, stop)

    def test_limits_of_the_plan_are_explained(self):
        self.connect()
        for code, status, words in (("subscription_sharing_usage_limit_exceeded", 429, "Manage usage"),
                                    ("subscription_sharing_user_not_eligible", 403, "Plus or Pro")):
            for reply in ((status, json.dumps({"error": {"code": code}}).encode()),
                          (200, events({"type": "response.failed", "response": {"error": {"code": code}}}))):
                self.world.replies["/responses"] = reply
                with self.assertRaisesRegex(AiError, words):
                    CHATGPT.ask(self.store, ASKED)
        self.assertTrue(CHATGPT.is_connected(self.store.load()))

    def test_signing_out_tells_openai(self):
        self.connect()
        self.assertEqual(CHATGPT.disconnect(self.store), "")
        path, _, body = self.world.seen[-1]
        self.assertEqual((path, dict(urllib.parse.parse_qsl(body.decode()))["token"]), ("/revoke", "refresh-1"))
        self.assertFalse(CHATGPT.is_connected(self.store.load()))
        self.connect()
        self.world.replies["/revoke"] = 500, b""
        self.assertIn("could not be told", CHATGPT.disconnect(self.store))
        self.assertNotIn("refresh-2", self.store.load())


class AccountTests(unittest.TestCase):
    def test_the_one_last_chosen_answers_and_another_steps_in_when_it_is_removed(self):
        accounts = Accounts(keys.SessionKeys)
        self.assertIsNone(accounts.in_use())
        accounts.store(DEEPSEEK).save(KEY)  # as a version that knew only DeepSeek left it
        self.assertIs(accounts.in_use(), DEEPSEEK)
        accounts.connect(CLAUDE, KEY)
        self.assertIs(accounts.in_use(), CLAUDE)
        accounts.use(DEEPSEEK)
        self.assertIs(accounts.in_use(), DEEPSEEK)
        DEEPSEEK.disconnect(accounts.store(DEEPSEEK))
        self.assertIs(accounts.in_use(), CLAUDE)

    def test_each_key_has_its_own_place(self):
        names = []
        Accounts(lambda name: names.append(name) or keys.SessionKeys())
        self.assertEqual(len(set(names)), 5)
        self.assertIn("VitaForge: DeepSeek key", names)  # where the first version put it


class KeyTests(unittest.TestCase):
    def check(self, store):
        self.assertEqual(store.load(), "")
        store.delete()
        for key in (KEY, KEY + "-new"):
            store.save(key)
            self.assertEqual(store.load(), key)
        store.delete()
        self.assertEqual(store.load(), "")

    def test_a_key_can_be_kept_changed_and_removed(self):
        self.check(keys.SessionKeys())

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_windows_keeps_a_key_until_it_is_removed(self):
        store = keys.WindowsKeys(f"VitaForge test {uuid.uuid4()}")  # never the name a real key is under
        self.addCleanup(store.delete)
        self.check(store)
        store.save(KEY)
        self.assertEqual(keys.WindowsKeys(store.name).load(), KEY)


class AnswerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = ProjectStore().create(Path(temporary.name).resolve() / "project", "Space")
        self.answers = Answers(self.project)
        self.said = [{"role": "user", "content": "Why?", "cost": None, "cut": False},
                     {"role": "assistant", "content": "Because é", "cost": .01, "cut": True}]

    def test_a_conversation_is_kept(self):
        self.assertEqual((self.answers.load("one"), self.answers.answered()), ([], set()))
        self.answers.save("one", self.said)
        self.assertEqual((self.answers.load("one"), self.answers.answered()), (self.said, {"one"}))

    def test_which_chat_a_result_was_asked_about_in(self):
        old, new = "20261225T000000Z-source-0123abcd", "20261226T000000Z-source-0123abcd"
        self.answers.save(old, self.said)  # from before there was a chat page: the file is named after the result
        said = [{**self.said[0], "typed": "Why?", "about": new, "about_words": "a build"}, {**self.said[1], "ai": "Claude"}]
        self.answers.save("chat-1", said)
        os.utime(self.answers.folder / f"{old}.json", (1, 1))
        self.assertEqual(self.answers.load("chat-1"), said)
        self.assertEqual(self.answers.chats(), ["chat-1", old])
        self.assertEqual((self.answers.about(old), self.answers.about(new), self.answers.about("x")), (old, "chat-1", None))
        self.assertEqual(self.answers.answered(), {old, new})
        self.assertEqual(self.answers.advice(new), "Because é")
        self.answers.save("chat-1", said + [{**said[0], "about": "later"}, said[1]])
        self.assertEqual(self.answers.advice(new), "")  # its last answer is about something else

    def test_the_chat_used_last_is_the_projects_until_it_is_cleared(self):
        self.assertIsNone(self.answers.current())
        self.answers.save("old", self.said)
        self.answers.save("new", self.said)
        os.utime(self.answers.folder / "old.json", (1, 1))
        self.assertEqual(self.answers.current(), "new")
        self.answers.save("new", self.said, cleared=True)
        for answers in (self.answers, Answers(self.project)):
            self.assertIsNone(answers.current())
            self.assertEqual((answers.chats(), answers.load("new")), (["new", "old"], self.said))

    def test_a_damaged_file_counts_as_no_conversation(self):
        self.answers.save("one", self.said)
        for text in ("", "[]", "{", '{"said": 3}', '{"said": [1, 2]}', '{"said": [{"content": "x"}]}',
                     '{"said": [{"content": 1}, {"content": 2}]}', "[" * 100_000):
            (self.answers.folder / "one.json").write_text(text, encoding="utf-8")
            self.assertEqual(self.answers.load("one"), [], text[:40])


@unittest.skipIf(tk is None, "Tk is not installed")
class WindowTests(unittest.TestCase):
    def setUp(self):
        gc.collect()  # see setUpModule
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.accounts = Accounts(keys.SessionKeys)
        self.keys = self.accounts.store(DEEPSEEK)
        for change in (mock.patch.dict(os.environ, {"VITAFORGE_CONFIG_DIR": str(root / "config")}),
                       mock.patch.object(app_module, "Accounts", lambda: self.accounts)):
            change.start()
            self.addCleanup(change.stop)
        store = ProjectStore()
        self.project = store.create(root / "project", "Space")
        source = make_source(root / "space-game")
        store.attach(self.project, "source", source)
        InspectionService(store).save_snapshot(
            self.project, build([error("GL/glew.h: No such file or directory")], artifact_metadata("source", source)))
        Workspace().remember(self.project)

    def open_window(self):
        try:
            window = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no window can be opened: {exc}")
        self.addCleanup(window.destroy)
        app = app_module.VitaForgeApp(window)
        app._switch_tab("inspections")
        window.update()
        return app

    def wait(self, app, ended, dialog=None):
        until = time.monotonic() + 10
        while not ended():
            self.assertLess(time.monotonic(), until, dialog and dialog.note.cget("text"))
            app.root.update()
            time.sleep(.01)

    def ask(self, app):
        app._open_ask_ai()
        app.root.update()
        return app.chat

    @staticmethod
    def press(app, name):
        app.root.update()
        app.scene.targets[name].invoke()
        app.root.update()

    @staticmethod
    def said(chat):
        return chat.talk.get("1.0", "end")

    def typed(self, app, text):
        app.chat.entry.delete("1.0", "end")
        app.chat.entry.insert("1.0", text)
        app.root.update()

    def sent_text(self, app):
        """What the window that shows everything says."""
        self.press(app, "sent")
        text = app.chat._sent_box.get("1.0", "end-1c")
        app.chat._sent_window.destroy()
        return text

    def test_connecting_checks_the_key_and_only_then_keeps_it(self):
        app = self.open_window()
        self.assertEqual(app.scene.targets["ai"].text, "Connect your own AI")
        with pretend(status=401) as seen:
            app.scene.targets["ai"].invoke()
            dialog = app._connect_dialog
            dialog.choices["deepseek"].invoke()
            dialog.entry.insert(0, "no")
            dialog.connect_button.invoke()
            self.wait(app, lambda: not dialog._job)
            self.assertIn("does not look like a key", dialog.note.cget("text"))
            self.assertEqual(seen, [])
            dialog.entry.delete(0, "end")
            dialog.entry.insert(0, KEY)
            dialog.connect_button.invoke()
            self.wait(app, lambda: "did not accept" in dialog.note.cget("text"), dialog)
        self.assertEqual((self.keys.load(), dialog.entry.cget("show")), ("", "•"))
        with pretend(json.dumps(CREDIT).encode()):
            dialog.connect_button.invoke()
            self.wait(app, self.keys.load)
        self.assertEqual(app.scene.targets["ai"].text, "AI: DeepSeek")
        dialog.remove_button.invoke()
        self.wait(app, lambda: not dialog._job)
        self.assertEqual((self.keys.load(), app.scene.targets["ai"].text), ("", "Connect your own AI"))

    def test_nothing_is_sent_until_send_is_pressed_and_then_exactly_what_was_shown(self):
        self.keys.save(KEY)
        app = self.open_window()
        with pretend(stream("Try **this**:\n```c\nint x;\n```")) as seen:
            chat = self.ask(app)
            self.assertEqual(app.current_tab, "chat")
            self.typed(app, "My own words.")
            shown = self.sent_text(app)
            self.assertIn("GL/glew.h", shown)
            self.assertIn("at most", chat._cost)
            self.assertEqual(seen, [])
            self.press(app, "send")
            self.assertEqual(chat.entry.get("1.0", "end-1c"), "")
            self.wait(app, lambda: not chat.now.job)
            self.assertEqual([body["messages"] for _, _, body in seen],
                             [[{"role": "user", "content": f"My own words.\n\n{shown}"}]])
            self.assertIn("My own words.", self.said(chat))
            self.assertIn("Try this:\nint x;\n", self.said(chat))
            self.assertIn("This answer cost", self.said(chat))
            self.assertNotIn("sent", app.scene.targets)  # it has the result now, so it is not sent again
            self.typed(app, "It did not help")
            chat.entry.event_generate("<Return>")
            self.wait(app, lambda: len(chat.now.said) == 4)
            self.assertEqual(seen[1][2]["messages"][2], {"role": "user", "content": "It did not help"})
            self.assertEqual([turn["role"] for turn in seen[1][2]["messages"]], ["user", "assistant", "user"])
            self.assertEqual(len(seen), 2)
        app._switch_tab("inspections")
        self.assertEqual(app.scene.targets["ask"].text, "See the answer")
        for path in self.project.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(KEY.encode(), path.read_bytes(), path)
        with pretend() as seen:
            again = self.open_window()
            again._open_ask_ai()
            self.assertEqual(again.chat.now.said, chat.now.said)
            self.typed(again, "Half a question")
            self.press(again, "clear")
            self.assertEqual((again.chat.now.said, again.chat.entry.get("1.0", "end-1c")), ([], "Half a question"))
            self.assertIn("GL/glew.h", self.sent_text(again))
            self.assertNotIn("clear", again.scene.targets)
            again = self.open_window()  # it stays cleared
            again._switch_tab("chat")
            self.assertEqual(again.chat.now.said, [])
            self.press(again, "log")
            log = again.chat._log_box.get("1.0", "end")
            for words in ("My own words.", "Also sent: package build", "Try this:\nint x;\n", "It did not help"):
                self.assertIn(words, log)
            again.chat._log_window.destroy()
            again._switch_tab("inspections")
            self.press(again, "ask")  # the answer is only in the log now
            self.assertIn("My own words.", again.chat._log_box.get("1.0", "end"))
            again.chat._log_window.destroy()
            self.assertEqual(seen, [])

    def test_what_goes_with_a_message_can_be_changed_or_left_out(self):
        self.keys.save(KEY)
        app = self.open_window()
        chat = self.ask(app)
        self.press(app, "sent")
        chat._sent_box.delete("1.0", "end")
        chat._sent_box.insert("1.0", "only this")
        chat._use_sent()
        with pretend(stream("Yes.")) as seen:
            self.typed(app, "Why?")
            chat.send()
            self.wait(app, lambda: not chat.now.job)
            self.press(app, "clear")
            self.press(app, "leave")
            self.assertNotIn("sent", app.scene.targets)
            self.typed(app, "What is a Vita?")
            chat.send()
            self.wait(app, lambda: not chat.now.job)
        self.assertEqual([body["messages"][0]["content"] for _, _, body in seen], ["Why?\n\nonly this", "What is a Vita?"])

    def test_what_was_left_out_stays_out_until_it_is_added(self):
        self.keys.save(KEY)
        app = self.open_window()
        chat = self.ask(app)

        def send(text):
            self.typed(app, text)
            app.chat.send()
            self.wait(app, lambda: not app.chat.now.job)
        with pretend(stream("Yes.")) as seen:
            self.press(app, "leave")
            app._open_ask_ai()
            send("One")
            self.assertTrue(chat.now.left_out)
            send("Two")
            first = chat.now.id
            send("Three")
            app = self.open_window()  # as if VitaForge had been closed in between
            app._switch_tab("chat")
            self.assertEqual(app.chat.now.id, first)
            send("Four")
            self.press(app, "leave")
            send("Five")
        sent = [body["messages"][-1]["content"] for _, _, body in seen]
        self.assertEqual(sent[:4], ["One", "Two", "Three", "Four"])
        self.assertIn("GL/glew.h", sent[4])

    def test_changes_to_what_is_sent_outlast_other_projects_new_files_and_a_clear(self):
        self.keys.save(KEY)
        app = self.open_window()
        chat = self.ask(app)
        self.press(app, "sent")
        original = chat._sent_box.get("1.0", "end-1c")
        chat._sent_box.delete("1.0", "end")
        chat._sent_box.insert("1.0", "only this")
        chat._use_sent()
        self.typed(app, "Why?")
        other = ProjectStore().create(self.project.root.parent / "other", "Other")
        app._activate_project(other, "")
        app._activate_project(ProjectStore().open(self.project.root), "")
        app._switch_tab("chat")
        self.assertEqual(chat._next()["content"], "Why?\n\nonly this")
        moved = make_source(self.project.root.parent / "moved")
        ProjectStore().attach(app.project, "source", moved)
        app._refresh()
        self.assertEqual(chat._next()["content"], "Why?\n\nonly this")
        chat.now.said = [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]
        chat.clear()
        self.assertEqual(chat._next()["content"], "Why?\n\nonly this")
        self.press(app, "sent")
        chat._sent_box.delete("1.0", "end")
        chat._sent_box.insert("1.0", chat._write_background(chat._attached()[0]))
        chat._use_sent()
        self.assertIn("GL/glew.h", original)
        self.assertIn("GL/glew.h", chat._next()["content"])

    def test_a_long_chat_sends_only_its_latest_part_and_says_so(self):
        self.keys.save(KEY)
        app = self.open_window()
        chat = self.ask(app)
        with pretend(stream("Yes.")):
            chat.send()
            self.wait(app, lambda: not chat.now.job)
        report = chat.now.said[0]["about"]
        self.assertIsNone(chat._attached())
        long = [{"role": role, "content": f"{number} " + "x" * 4000, "cost": None, "cut": False}
                for number in range(8) for role in ("user", "assistant")]
        starts = []
        for turns in range(0, 17, 2):
            chat.now.said[2:] = long[:turns]
            starts.append(chat.now.start())
            self.assertLessEqual(sum(len(turn["content"]) for turn in chat.now.history()), chat_module.MEMORY)
        self.assertEqual(starts[0], 0)
        self.assertEqual(len(set(starts)), 3)  # it moves seldom
        app._refresh()
        self.assertIn(chat_module.LINE, self.said(chat))
        self.assertIn("below the line", chat._cost)
        self.assertEqual(chat._attached()[0], report)  # it no longer has the result, so it goes again
        self.typed(app, "And now?")
        with pretend(stream("Yes.")) as seen:
            chat.send()
            self.wait(app, lambda: not chat.now.job)
        messages = seen[0][2]["messages"]
        self.assertEqual(messages[0]["content"], chat.now.said[starts[-1]]["content"])
        self.assertIn("GL/glew.h", messages[-1]["content"])
        self.assertEqual(len(Answers(self.project).load(chat.now.id)), 20)
        chat.now.said = [{**turn, "content": "x" * 60_000} for turn in long[:2]]
        self.assertEqual(chat.now.history(), [])

    def test_a_question_that_fails_while_another_project_is_open_is_there_on_return(self):
        self.keys.save(KEY)
        app = self.open_window()
        chat, hold = self.ask(app), threading.Event()
        asked = chat.now
        self.typed(app, "My own words.")
        self.addCleanup(hold.set)
        with pretend(status=402, hold=hold):
            chat.send()
            app._activate_project(ProjectStore().create(self.project.root.parent / "other", "Other"), "")
            hold.set()
            self.wait(app, lambda: not asked.job)
        self.assertEqual(chat.entry.get("1.0", "end-1c"), "")
        app._activate_project(ProjectStore().open(self.project.root), "")
        self.assertEqual(chat.entry.get("1.0", "end-1c"), "My own words.")
        self.assertIn("no credit", chat.now.note)

    def test_the_chat_works_when_nothing_failed_and_in_a_new_project(self):
        self.keys.save(KEY)
        store = ProjectStore()
        InspectionService(store).run(self.project, "source")
        app = self.open_window()
        self.press(app, "ask")
        self.assertEqual(app.chat.entry.get("1.0", "end-1c"), chat_module.MEANS)
        self.assertIn("checked the game's source code", self.sent_text(app))
        app._activate_project(store.create(self.project.root.parent / "empty", "Empty"), "")
        self.assertEqual(app.scene.targets["help"].text, "Open AI chat")
        self.press(app, "help")
        self.assertIn("Project: Empty", self.sent_text(app))
        self.press(app, "idea-0")
        with pretend(stream("Source code.")) as seen:
            self.press(app, "send")
            self.wait(app, lambda: not app.chat.now.job)
        self.assertEqual(len(seen), 1)

    def test_a_question_that_fails_or_is_stopped_is_given_back(self):
        self.keys.save(KEY)
        app = self.open_window()
        chat = self.ask(app)
        self.typed(app, "My own words.")
        with pretend(status=402):
            chat.send()
            self.wait(app, lambda: "no credit" in chat.now.note)
        app.root.update()
        self.assertIn("no credit", chat.now.note)
        self.assertEqual(chat.entry.get("1.0", "end-1c"), "My own words.")
        with pretend(hold=threading.Event()):
            chat.send()
            self.wait(app, lambda: "thinking" in self.said(chat))
            self.typed(app, "And this.")
            self.press(app, "stop")
        self.assertIn("Stopped", chat.now.note)
        self.assertEqual((chat.entry.get("1.0", "end-1c"), chat.now.said), ("My own words.\n\nAnd this.", []))
        self.assertEqual(Answers(self.project).answered(), set())

    def test_an_answer_is_kept_when_another_project_is_opened_meanwhile(self):
        self.keys.save(KEY)
        app = self.open_window()
        chat, hold = self.ask(app), threading.Event()
        asked = chat.now
        self.typed(app, "Why?")
        self.addCleanup(hold.set)
        with pretend(stream("Because."), hold=hold):
            chat.send()
            app._activate_project(ProjectStore().create(self.project.root.parent / "other", "Other"), "")
            self.assertEqual((chat.now.said, chat.entry.get("1.0", "end-1c")), ([], ""))
            hold.set()
            self.wait(app, lambda: not asked.job)
        self.assertEqual(chat.now.said, [])
        self.assertEqual([turn["content"] for turn in Answers(self.project).load(asked.id)][1:], asked.said[1:] and ["Because."])
        app._activate_project(ProjectStore().open(self.project.root), "")
        self.assertIs(chat.now, asked)

    def test_removing_the_project_while_an_answer_is_coming(self):
        """The chat moves to the project that is shown next, and a late answer does not bring the files back."""
        self.keys.save(KEY)
        other = ProjectStore().create(self.project.root.parent / "other", "Other")
        Workspace().remember(other)
        for files in (False, True):
            Workspace().remember(self.project)
            app = self.open_window()
            app._activate_project(ProjectStore().open(self.project.root), "")
            chat, hold = self.ask(app), threading.Event()
            asked = chat.now
            self.typed(app, "Why?")
            self.addCleanup(hold.set)
            with pretend(stream("Because."), hold=hold), mock.patch.object(removal, "has_recycle_bin", return_value=True), \
                    mock.patch.object(removal, "recycle", lambda paths, _window: [shutil.rmtree(path) for path in paths]):
                chat.send()
                stop = asked.job.stop
                app.scene.targets["remove"].invoke()
                dialog = app._remove_dialog
                if files:
                    dialog.box.invoke()
                dialog.confirm.invoke()
                self.wait(app, lambda: app.project.root == other.root)
                self.assertEqual(chat.now.project.root, other.root)
                hold.set()
                self.wait(app, lambda: not asked.job)
                app.root.update()
            self.assertEqual(stop.is_set(), files)
            self.assertEqual(self.project.state_dir.exists(), not files)
            if files:
                with self.assertRaises(OSError):
                    asked.answers.save(asked.id, self.project.reports)
            else:
                self.assertEqual(asked.answers.load(asked.id)[1]["content"], "Because.")

    def test_marks_that_are_never_closed_cut_nothing_off(self):
        self.keys.save(KEY)
        app = self.open_window()
        with pretend(stream("**Warning: do not delete\n`main.c is needed\n**Bold** and `code`")):
            chat = self.ask(app)
            chat.send()
            self.wait(app, lambda: not chat.now.job)
        self.assertIn("**Warning: do not delete\n`main.c is needed\nBold and code\n", self.said(chat))
        before = chat._cost
        self.typed(app, "x" * 150_000)
        self.assertNotEqual(chat._cost, before)

    def test_without_an_ai_the_question_can_still_be_copied_and_one_connected(self):
        app = self.open_window()
        with pretend(json.dumps(CREDIT).encode()) as seen:
            chat = self.ask(app)
            self.assertNotIn("send", app.scene.targets)
            self.assertIn("No AI is connected", chat._cost)
            self.typed(app, "Why?")
            shown, copied = self.sent_text(app), []
            with mock.patch.object(app.root, "clipboard_clear", copied.clear), \
                    mock.patch.object(app.root, "clipboard_append", copied.append):
                self.press(app, "copy")
            self.assertEqual(copied, [f"Why?\n\n{shown}"])
            self.assertIn("Copied", chat.now.note)
            chat.entry.event_generate("<Return>")
            self.assertIsNone(chat.now.job)
            self.press(app, "connect")
            dialog = app._connect_dialog
            dialog.choices["deepseek"].invoke()
            dialog.entry.insert(0, KEY)
            dialog.connect_button.invoke()
            self.wait(app, self.keys.load)
            dialog.close()
            self.assertIn("send", app.scene.targets)
            self.assertEqual([path for path, _, _ in seen], ["/user/balance"])

    def test_an_answer_from_before_the_chat_page_is_still_shown(self):
        report = self.project.reports[-1]["id"]
        Answers(self.project).save(report, [
            {"role": "user", "content": "I'm using VitaForge, a long text", "cost": None, "cut": False},
            {"role": "assistant", "content": "An old answer", "cost": .01, "cut": False}])
        app = self.open_window()
        self.assertEqual(app.scene.targets["ask"].text, "See the answer")
        chat = self.ask(app)
        self.assertIn("An old answer", self.said(chat))
        self.assertNotIn("a long text", self.said(chat))
        chat.see_sent(chat.now.said[0])
        self.assertIn("a long text", chat._sent_box.get("1.0", "end"))
        chat._sent_window.destroy()

    def test_the_page_fits_the_smallest_window(self):
        self.keys.save(KEY)
        app = self.open_window()
        app.root.geometry("1040x700")
        with pretend(stream("word " * 2000)):
            chat = self.ask(app)
            self.typed(app, "why " * 300)
            chat.send()
            self.wait(app, lambda: not chat.now.job)
        app.root.update()
        width, height = app._size
        for name, target in app.scene.targets.items():
            self.assertLessEqual(target.home[2], width, name)
        x, y = app.scene.coords(chat._items[1])
        self.assertLess(y + float(app.scene.itemcget(chat._items[1], "height")), height - 48)
        self.assertGreater(float(app.scene.itemcget(chat._items[0], "height")), 200)
        self.assertLess(chat.talk.yview()[1], 1)

    def test_signing_in_with_chatgpt_and_then_changing_to_claude(self):
        app = self.open_window()
        world = PretendOpenAI()
        with world.running(), pretend(claude_stream("Claude's."), service=CLAUDE) as claude, \
                mock.patch.object(CLAUDE, "check_key", lambda _key: "The key works."):
            app._open_ai_settings()
            dialog = app._connect_dialog
            words = " ".join(label.cget("text") for row in dialog.body.winfo_children() for label in row.winfo_children()
                             if isinstance(label, tk.Label))
            for part in ("Privacy:", "email address", "nobody but OpenAI"):  # before the browser opens
                self.assertIn(part, words)
            dialog.choices["chatgpt"].invoke()
            self.wait(app, lambda: self.accounts.is_connected(CHATGPT), dialog)
            self.assertEqual(app.scene.targets["ai"].text, "AI: ChatGPT")
            dialog.close()
            chat = self.ask(app)
            self.assertIn("plan", chat._cost)
            self.press(app, "send")
            self.wait(app, lambda: not chat.now.job)
            self.assertNotIn("cost", self.said(chat).split("Because.")[1])
            app._open_ai_settings()
            dialog = app._connect_dialog
            dialog.other_button.invoke()
            self.assertEqual(dialog.choices["chatgpt"].cget("text"), "Use ChatGPT")
            dialog.choices["claude"].invoke()
            dialog.entry.insert(0, KEY)
            dialog.connect_button.invoke()
            self.wait(app, lambda: self.accounts.in_use() is CLAUDE, dialog)
            dialog.close()
            self.assertIn("Claude gets", chat._cost)
            self.typed(app, "And?")
            sent = len(claude)
            self.press(app, "send")
            self.wait(app, lambda: len(chat.now.said) == 4)
            self.assertEqual(len(claude), sent + 1)
            self.assertEqual([turn.get("ai") for turn in Answers(self.project).load(chat.now.id)], [None, "ChatGPT", None, "Claude"])

    def test_going_back_while_the_browser_is_open_stops_the_wait(self):
        app = self.open_window()
        world = PretendOpenAI()
        world.answer = lambda _asked: None
        with world.running():
            app._open_ai_settings()
            dialog = app._connect_dialog
            dialog.choices["chatgpt"].invoke()
            stop = dialog._job.stop
            dialog.back()
            self.assertTrue(stop.is_set())
            self.assertIsNone(dialog._job)
            dialog.close()

    def test_a_password_store_that_fails_is_explained(self):
        app = self.open_window()
        with mock.patch.object(self.keys, "load", side_effect=OSError(5, "Access is denied")):
            app._refresh()
            app._open_ai_settings()
            self.assertIn("Access is denied", app._connect_dialog.note.cget("text"))
            app._connect_dialog.close()
            self.assertIn("Access is denied", self.ask(app)._cost)
            self.assertIn("copy", app.scene.targets)


if __name__ == "__main__":
    unittest.main()
