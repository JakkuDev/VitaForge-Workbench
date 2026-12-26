"""OpenAI's AIs, paid for in one of two ways: with a key and its own credit, or with the user's ChatGPT plan.

The plan way is "Sign in with ChatGPT" for open-source apps: developers.openai.com/siwc/token-sharing-open-source.
"""
from __future__ import annotations

import json
import time
from threading import Event, Lock

from . import chatgpt_login as login
from .service import MAX_ANSWER_TOKENS, AiError, Reading, Refused, Service, Stopped

_STATUS = {"rate_limit_exceeded": 429, "insufficient_quota": 402, "billing_hard_limit_reached": 402,
           "invalid_api_key": 401, "model_not_found": 404, "server_is_overloaded": 503}
_PLAN = {
    "subscription_sharing_user_not_eligible": "Your ChatGPT account cannot be used in other apps. This needs a Plus or Pro "
        "plan, and a workplace can switch it off. You can still copy a question in AI chat and paste it into ChatGPT.",
    "subscription_sharing_usage_limit_exceeded": "You have reached a limit in ChatGPT: your plan's, or one set for VitaForge. "
        "Choose Manage usage to see which.",
    "subscription_sharing_usage_unavailable": "ChatGPT could not check how much of your plan is left. Try again in a few minutes.",
    "subscription_sharing_user_unavailable": "ChatGPT could not look up your account just now. Try again in a few minutes.",
    "subscription_sharing_invalid_user": "ChatGPT did not recognise the sign-in. If this happens again, sign out and connect again.",
}


class OpenAI(Service):
    id = "openai"
    name = company = "OpenAI"
    url = "https://api.openai.com/v1"
    key_page = "https://platform.openai.com/api-keys"
    website = "OpenAI's platform website"
    model = "gpt-6.2-sol"
    input_price, output_price = 2.0, 10.0  # developers.openai.com/api/docs/pricing
    usual_cost = "a few cents"
    notice = "OpenAI, which makes ChatGPT, is a separate company with its own terms and privacy policy."
    silence_seconds = 150  # it can say nothing while it thinks

    def check_key(self, key: str) -> str:
        self._get("/models", key)
        return "The key works. OpenAI does not tell VitaForge how much credit you have."

    def problem(self, refused: Refused) -> str:
        return super().problem(Refused(_STATUS.get(refused.code, refused.status)))

    def _question(self, messages, store):
        return self.url + "/responses", {
            "model": self.model, "input": messages, "max_output_tokens": MAX_ANSWER_TOKENS, "stream": True, "store": False}

    def _read(self, part: dict, reading: Reading) -> None:
        kind = part.get("type")
        if kind in ("response.output_text.delta", "response.refusal.delta"):  # it declines in words of its own
            reading.text.append(str(part["delta"]))
        elif kind in ("response.completed", "response.incomplete"):
            response = part["response"]
            if usage := response.get("usage"):
                reading.tokens_in, reading.tokens_out = int(usage["input_tokens"]), int(usage["output_tokens"])
            reason = (response.get("incomplete_details") or {}).get("reason")
            reading.done, reading.whole = True, kind == "response.completed"
            reading.ran_out, reading.declined = reason == "max_output_tokens", reason == "content_filter"
        elif kind in ("response.failed", "error"):
            error = part["response"]["error"] if kind == "response.failed" else part.get("error") or part
            raise Refused(500, str(error.get("code") or ""))


class ChatGptPlan(OpenAI):
    """What is saved is not a key but a short record of the sign-in. The pass that OpenAI gives out for an hour at a
    time stays in memory."""

    id = "chatgpt"
    name = "ChatGPT"
    signs_in = True
    usage_page = "https://chatgpt.com/settings/usage"

    def __init__(self):
        self._lock = Lock()
        self._pass = ("", "", 0.0)  # the refresh token it goes with, the pass itself, when it ends
        self._unsaved = ("", "")  # a refresh token that could not be saved, after the used one that is still saved

    @staticmethod
    def _record(saved: str) -> dict:
        try:
            record = json.loads(saved)
            return {name: str(record.get(name) or "") for name in ("host", "client", "user", "email", "refresh", "model")}
        except (ValueError, AttributeError):
            return dict.fromkeys(("host", "client", "user", "email", "refresh", "model"), "")

    def is_connected(self, saved: str) -> bool:
        return bool(self._record(saved)["refresh"])

    def account(self, saved: str) -> str:
        return self._record(saved)["email"]

    def _keep(self, tokens: dict) -> None:
        self._pass = (tokens["refresh_token"], tokens["access_token"], time.monotonic() + tokens["expires_in"] - 60)

    def connect(self, _pasted: str, store, stop: Event) -> tuple[str, str]:
        record = self._record(store.load())
        try:
            record = login.sign_in(record, stop)
        except (AiError, Stopped):
            # Which app this is belongs to one ChatGPT account. The next try starts afresh, in case this was another one.
            store.save(json.dumps({"host": record["host"]}))
            raise
        tokens = record.pop("tokens")
        record["model"] = self._choose_model(tokens["access_token"])
        with self._lock:
            self._keep(tokens)
        return json.dumps(record), "Signed in" + (f" as {record['email']}." if record["email"] else ".")

    def _choose_model(self, token: str) -> str:
        """The usual one if this plan has it, or else the first that ChatGPT offers."""
        try:
            offered = [entry["slug"] for entry in self._get("/models", token)["models"] if entry.get("visibility") == "list"]
        except (KeyError, TypeError, AttributeError):
            offered = []
        if not offered:
            raise AiError("You are signed in, but ChatGPT offered no AI that VitaForge can use with your plan.")
        return self.model if self.model in offered else str(offered[0])

    def _secret(self, store) -> str:
        with self._lock:  # each refresh token works once, so two questions must not use the same one
            record = self._record(store.load())
            if not record["refresh"]:
                raise AiError("You are not signed in to ChatGPT.")
            if record["refresh"] == self._unsaved[0]:
                record["refresh"] = self._unsaved[1]
            if self._pass[0] == record["refresh"] and time.monotonic() < self._pass[2]:
                return self._pass[1]
            try:
                tokens = login.renew(record)
            except login.SignedOut:
                store.save(json.dumps({**record, "refresh": ""}))
                raise AiError("Your ChatGPT sign-in has ended. Choose the AI button at the bottom left to sign in again.") from None
            self._keep(tokens)
            used = self._record(store.load())["refresh"]
            try:
                store.save(json.dumps({**record, "refresh": tokens["refresh_token"]}))
                self._unsaved = ("", "")
            except OSError:  # it still works until VitaForge closes
                self._unsaved = (used, tokens["refresh_token"])
            return tokens["access_token"]

    def disconnect(self, store) -> str:
        """Sign out at OpenAI's end too. Which app this is stays saved, so that signing in again is the same app."""
        with self._lock:
            record = self._record(store.load())
            if record["refresh"] and record["refresh"] == self._unsaved[0]:
                record["refresh"] = self._unsaved[1]
            self._pass, self._unsaved = ("", "", 0.0), ("", "")
            ended = login.revoke(record)
            store.save(json.dumps({**record, "refresh": "", "email": ""}))
        return "" if ended else ("Signed out on this PC, but ChatGPT could not be told. To be sure, disconnect VitaForge in "
                                 "ChatGPT's settings.")

    def _check_private(self, secret, messages):
        pass  # there is no key that could have been pasted

    def problem(self, refused: Refused) -> str:
        if refused.code in _PLAN:
            return _PLAN[refused.code]
        if refused.status == 401:
            self._pass = ("", "", 0.0)
            return "ChatGPT did not accept the sign-in. Try again, and if that does not help, sign out and connect again."
        if refused.status == 403:
            return ("ChatGPT does not allow this for your account or country. You can still copy the question and paste "
                    "it into ChatGPT.")
        return super().problem(refused)

    def _question(self, messages, store):
        # A plan does not allow a limit on the answer's length, so ANSWER_SECONDS is the only one.
        return self.url + "/responses", {
            "model": self._record(store.load())["model"] or self.model, "input": messages, "stream": True, "store": False}

    def cost_note(self, messages):
        return "Uses your ChatGPT plan, so there is no charge for each question. It counts towards your plan's limits."

    def brief_cost(self, messages):
        return "Counts towards your ChatGPT plan, with no extra charge."

    def _cost(self, reading):
        return None
