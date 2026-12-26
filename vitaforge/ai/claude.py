"""Claude, with a key from the Claude Console. Anthropic does not let other apps use a Claude plan (Pro or Max):
code.claude.com/docs/en/legal-and-compliance."""
from __future__ import annotations

from .service import MAX_ANSWER_TOKENS, Reading, Refused, Service

_STATUS = {"rate_limit_error": 429, "overloaded_error": 529, "billing_error": 402, "authentication_error": 401,
           "permission_error": 403, "invalid_request_error": 400}


class Claude(Service):
    id = "claude"
    name, company = "Claude", "Anthropic"
    url = "https://api.anthropic.com"
    key_page = "https://platform.claude.com/settings/keys"
    website = "the Claude Console website"
    model = "claude-opus-5-6"
    input_price, output_price = 4.0, 20.0  # platform.claude.com/docs/en/about-claude/pricing
    usual_cost = "a few cents"
    notice = ("Claude is made by Anthropic, a separate company with its own terms and privacy policy. It keeps questions "
              "to this Claude model for at least 30 days.")
    silence_seconds = 120

    def _headers(self, key):
        return {"X-api-key": key, "Anthropic-version": "2026-10-21"}

    def check_key(self, key: str) -> str:
        self._get("/v1/models", key)
        return "The key works. Anthropic does not tell VitaForge how much credit you have."

    def problem(self, refused: Refused) -> str:
        if refused.status == 400 and "credit balance" in refused.words:
            refused = Refused(402)
        return super().problem(refused)

    def _question(self, messages, store):
        return self.url + "/v1/messages", {
            "model": self.model, "max_tokens": MAX_ANSWER_TOKENS, "stream": True, "messages": messages}

    def _read(self, part: dict, reading: Reading) -> None:
        kind = part.get("type")
        if kind == "message_start":
            reading.tokens_in = int(part["message"]["usage"]["input_tokens"])
        elif kind == "content_block_delta" and part["delta"].get("type") == "text_delta":
            reading.text.append(str(part["delta"]["text"]))
        elif kind == "message_delta":
            reason = part["delta"].get("stop_reason")
            reading.tokens_out = int(part["usage"]["output_tokens"])
            reading.whole, reading.ran_out = reason == "end_turn", reason == "max_tokens"
            reading.declined = reason == "refusal"
        elif kind == "message_stop":
            reading.done = True
        elif kind == "error":
            raise Refused(_STATUS.get(part["error"].get("type"), 500))
