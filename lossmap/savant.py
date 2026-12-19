"""Minimal SubQ Savant streaming adapter. No disk cache, saved keys, or automatic retries."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

SAVANT = "subq-savant-1.4"
_API = "https://api.subq.ai/v1/chat/completions"

def estimate_tokens(text: str) -> int:
    """Approximate only: 3 characters/token, as in the study; not billing/tokenizer output."""
    return max(1, int(len(text) / 3.0) + 1)

class SavantError(Exception):
    """A provider or input error, safe for the CLI to display."""

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # Never forward a credential to another endpoint.

def read_events(response):
    parts, usage, finish, done = [], {}, None, False
    for line in response:
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            done = True
            break
        try:
            event = json.loads(payload)
        except (ValueError, UnicodeDecodeError) as exc:
            raise SavantError("Invalid event in Savant stream.") from exc
        if event.get("error"):
            raise SavantError("Savant reported an error during generation.")
        if event.get("usage"):
            usage = event["usage"]
        for choice in event.get("choices") or []:
            # Only retain user-facing content; ignore reasoning and other fields.
            content = (choice.get("delta") or {}).get("content")
            if isinstance(content, str):
                parts.append(content)
            finish = choice.get("finish_reason") or finish
    if not done:
        raise SavantError("Stream ended before completion. No result was accepted.")
    if finish == "length":
        raise SavantError("Savant reached the output limit. No partial result was accepted.")
    return {"content": "".join(parts), "raw": {"usage": usage, "choices": [{"finish_reason": finish}]}}

class SavantClient:
    def __init__(self):
        self._key = os.environ.get("SUBQ_API_KEY")
        if not self._key:
            raise SavantError("Set SUBQ_API_KEY in your own environment, or use the offline demo.")
        self._open = urllib.request.build_opener(NoRedirect()).open

    def chat(self, messages, *, label, model=SAVANT, reasoning_effort="medium",
             max_tokens=32000, response_schema=None, prompt_cache_key=None,
             stream=True, timeout=1800) -> dict[str, Any]:
        if not stream:
            raise ValueError("Only streaming requests are supported.")
        body = {"model": model, "messages": messages, "reasoning_effort": reasoning_effort,
                "max_tokens": max_tokens, "stream": True, "stream_options": {"include_usage": True}}
        if response_schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "strict": True, "name": response_schema["name"], "schema": response_schema["schema"]}}
        if prompt_cache_key:
            body["prompt_cache_key"] = prompt_cache_key
        req = urllib.request.Request(_API, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": "Bearer " + self._key, "Content-Type": "application/json",
            "Accept": "text/event-stream"})
        try:
            with self._open(req, timeout=timeout) as response:
                return read_events(response)
        except urllib.error.HTTPError as exc:
            raise SavantError(f"Savant returned HTTP {exc.code}; the request was not retried.") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise SavantError("Savant could not be reached; the request was not retried.") from exc
