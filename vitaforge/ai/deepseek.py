"""DeepSeek, with a key from platform.deepseek.com."""
from __future__ import annotations

import math

from .service import MAX_ANSWER_TOKENS, AiError, Reading, Service


class DeepSeek(Service):
    id = "deepseek"
    name = company = "DeepSeek"
    url = "https://api.deepseek.com"
    key_page = "https://platform.deepseek.com/api_keys"
    website = "DeepSeek's website"
    model = "deepseek-flash"
    input_price, output_price = 0.30, 1.20  # the dearest time of day, from api-docs.deepseek.com/quick_start/pricing
    usual_cost = "less than 1 cent"
    notice = "DeepSeek is a separate company, based in China, with its own terms and privacy policy."

    def check_key(self, key: str) -> str:
        data = self._get("/user/balance", key)
        try:
            found = [(str(info["currency"]), float(info["total_balance"])) for info in data["balance_infos"]]
            usable = data["is_available"]
        except (ValueError, KeyError, TypeError):
            raise AiError("DeepSeek's reply made no sense, so VitaForge could not check the key.") from None
        credit = " and ".join(f"{'$' if money == 'USD' else money + ' '}{amount:.2f}" for money, amount in found
                              if math.isfinite(amount)) or "not known"
        return f"Credit left: {credit}." + ("" if usable else " That is not enough to ask a question.")

    def _question(self, messages, store):
        return self.url + "/chat/completions", {
            "model": self.model, "messages": messages, "max_tokens": MAX_ANSWER_TOKENS, "stream": True,
            "stream_options": {"include_usage": True}}

    def _read(self, part: dict, reading: Reading) -> None:
        if usage := part.get("usage"):
            reading.tokens_in, reading.tokens_out = int(usage["prompt_tokens"]), int(usage["completion_tokens"])
        for choice in part.get("choices") or []:
            if piece := (choice.get("delta") or {}).get("content"):
                reading.text.append(str(piece))
            if reason := choice.get("finish_reason"):  # what it used is still to come
                reading.whole, reading.ran_out = reason == "stop", reason == "length"
