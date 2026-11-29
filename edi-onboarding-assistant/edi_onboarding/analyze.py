"""The pipeline: spec text -> LLM -> Pydantic check (with retries) -> sample file."""
from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import ValidationError

from .generator import generate_sample
from .llm import LLMClient
from .prompts import SYSTEM_PROMPT, build_retry_prompt, build_user_prompt
from .schema import RulesFile
from .validator import ValidationReport, validate_document


class SpecAnalysisError(RuntimeError):
    def __init__(self, message: str, errors: list[str]):
        super().__init__(message)
        self.errors = errors


@dataclass
class AnalysisResult:
    rules: RulesFile
    sample_edi: str
    sample_report: ValidationReport
    attempts: int


def format_errors(exc: ValidationError) -> list[str]:
    return [f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}" for e in exc.errors()][:20]


def analyze_spec(spec_text: str, llm: LLMClient, partner_name: str | None = None, max_attempts: int = 3) -> AnalysisResult:
    schema = RulesFile.model_json_schema()
    messages: list[dict] = [{"role": "user", "content": build_user_prompt(spec_text, partner_name)}]
    last_errors: list[str] = []

    for attempt in range(1, max_attempts + 1):
        raw = llm.extract_rules(SYSTEM_PROMPT, messages, schema)
        try:
            rules = RulesFile.model_validate(raw)
        except ValidationError as exc:
            last_errors = format_errors(exc)
            messages += [
                {"role": "assistant", "content": json.dumps(raw)[:20000]},
                {"role": "user", "content": build_retry_prompt(last_errors)},
            ]
            continue

        rules_dict = rules.model_dump(mode="json")
        sample = generate_sample(rules_dict)
        report = validate_document(rules_dict, sample)  # self-consistency check
        return AnalysisResult(rules, sample, report, attempt)

    raise SpecAnalysisError(f"Model output failed schema validation after {max_attempts} attempts", last_errors)
