"""LLM access behind a tiny interface, so tests and demo mode need no API key."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol

DEFAULT_MODEL = "claude-sonnet-5-5"  # override with EDI_MODEL
TOOL_NAME = "submit_rules"
SAMPLES = Path(__file__).resolve().parent.parent / "samples"


class LLMOutputError(RuntimeError):
    pass


class LLMClient(Protocol):
    def extract_rules(self, system: str, messages: list[dict], schema: dict) -> dict: ...


class AnthropicClient:
    """Forces a tool call whose input_schema is the Pydantic JSON schema."""

    def __init__(self, model: str | None = None, max_tokens: int = 8192):
        import anthropic  # lazy import

        if not os.getenv("ANTHROPIC_API_KEY"):
            raise LLMOutputError("ANTHROPIC_API_KEY is not set (or use demo mode)")
        self._client = anthropic.Anthropic()
        self.model = model or os.getenv("EDI_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens

    def extract_rules(self, system: str, messages: list[dict], schema: dict) -> dict:
        resp = self._client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=messages,
            tools=[{
                "name": TOOL_NAME,
                "description": "Submit the extracted EDI validation rules.",
                "input_schema": schema,
            }],
            tool_choice={"type": "tool", "name": TOOL_NAME},
        )
        if resp.stop_reason == "max_tokens":
            raise LLMOutputError("Model output was truncated; the spec may be too large for one call")
        for block in resp.content:
            if block.type == "tool_use" and block.name == TOOL_NAME:
                return block.input
        raise LLMOutputError("Model did not call submit_rules")


class MockClient:
    """Returns canned responses in order (the last one repeats). Records calls."""

    def __init__(self, responses: list[dict]):
        self._responses = list(responses)
        self.calls: list[dict] = []

    def extract_rules(self, system: str, messages: list[dict], schema: dict) -> dict:
        self.calls.append({"system": system, "messages": list(messages)})
        if not self._responses:
            raise LLMOutputError("MockClient has no responses")
        return self._responses.pop(0) if len(self._responses) > 1 else self._responses[0]


def demo_client() -> MockClient:
    """Offline demo: replays the hand-written rules for samples/acme_850_spec.txt."""
    return MockClient([json.loads((SAMPLES / "acme_850_rules.json").read_text())])
