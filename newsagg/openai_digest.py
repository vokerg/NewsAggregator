"""Minimal, single-request Responses API transport for the digest experiment."""
from __future__ import annotations

from decimal import Decimal
import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .models import ValidationError

MODEL = "gpt-6-luna"
ENDPOINT = "https://api.openai.com/v1/responses"
INPUT_RATE = Decimal("0.10")
OUTPUT_RATE = Decimal("0.50")
MAX_RESPONSE_BYTES = 128_000


def estimate_usd(input_units: int, output_tokens: int) -> Decimal:
    return (input_units * INPUT_RATE + output_tokens * OUTPUT_RATE) / 1_000_000


def encode(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class ModelResponseError(ValidationError):
    def __init__(self, message: str, usage: dict | None = None):
        super().__init__(message)
        self.usage = usage


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OpenAIDigest:
    def __init__(self, key: str):
        self._key = key
        self._opener = build_opener(NoRedirect())

    @staticmethod
    def request_payload(instructions: str, evidence: dict, schema: dict,
                        name: str, max_tokens: int) -> dict:
        return {
            "model": MODEL,
            "instructions": instructions,
            "input": encode(evidence).decode("utf-8"),
            "reasoning": {"effort": "low"},
            "store": False,
            "max_output_tokens": max_tokens,
            "text": {"format": {"type": "json_schema", "name": name,
                                "strict": True, "schema": schema}},
        }

    def generate(self, payload: dict) -> tuple[dict, dict]:
        req = Request(ENDPOINT, data=encode(payload), headers={
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
        })
        try:
            with self._opener.open(req, timeout=60) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            raise ValidationError(f"OpenAI request failed (HTTP {exc.code})") from None
        except (URLError, TimeoutError, OSError):
            raise ValidationError("OpenAI request failed or timed out") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValidationError("OpenAI response exceeded size limit")
        try:
            result = json.loads(raw)
        except ValueError:
            raise ValidationError("OpenAI returned invalid JSON") from None
        if not isinstance(result, dict):
            raise ModelResponseError("OpenAI returned an invalid response")
        usage = result.get("usage")
        if not isinstance(usage, dict) or any(
            type(usage.get(key)) is not int or usage[key] < 0 for key in ("input_tokens", "output_tokens")
        ):
            raise ModelResponseError("OpenAI response omitted token usage")
        counters = {key: usage[key] for key in ("input_tokens", "output_tokens")}
        if result.get("status") != "completed":
            raise ModelResponseError("OpenAI response did not complete", counters)
        try:
            messages = [part for item in result["output"] if item["type"] == "message"
                        for part in item["content"]]
            if len(messages) != 1 or messages[0]["type"] != "output_text":
                raise ValueError
            output = json.loads(messages[0]["text"])
        except (TypeError, KeyError, ValueError):
            raise ModelResponseError("OpenAI returned no usable structured output", counters) from None
        return output, counters
