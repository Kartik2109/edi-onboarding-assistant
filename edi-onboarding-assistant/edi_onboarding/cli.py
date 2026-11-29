"""CLI.
  python -m edi_onboarding.cli analyze samples/acme_850_spec.txt --demo --out out/acme
  python -m edi_onboarding.cli analyze guide.pdf --partner "Acme" --out out/acme
  python -m edi_onboarding.cli validate out/acme/rules.json some_850.edi
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def cmd_analyze(args) -> int:
    from .analyze import SpecAnalysisError, analyze_spec
    from .extract import ExtractionError, extract_text
    from .llm import AnthropicClient, LLMOutputError, demo_client

    path = Path(args.spec)
    try:
        text = extract_text(path.read_bytes(), path.name)
        llm = demo_client() if args.demo else AnthropicClient()
        result = analyze_spec(text, llm, partner_name=args.partner)
    except (ExtractionError, LLMOutputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except SpecAnalysisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        for line in exc.errors:
            print(f"  - {line}", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "rules.json").write_text(result.rules.model_dump_json(indent=2))
    (out / "sample_850.edi").write_text(result.sample_edi)
    (out / "sample_report.json").write_text(json.dumps(result.sample_report.to_dict(), indent=2))
    lines = ["# Ambiguities to confirm with the partner", ""]
    for a in result.rules.ambiguities:
        lines.append(f"- **[{a.severity}] {a.location}**: {a.question}")
        if a.assumed_in_rules:
            lines.append(f"  - Assumed meanwhile: {a.assumed_in_rules}")
    (out / "ambiguities.md").write_text("\n".join(lines) + "\n")

    print(f"LLM calls: {result.attempts} | segments: {len(result.rules.segments)} | "
          f"ambiguities: {len(result.rules.ambiguities)} | sample valid: {result.sample_report.valid}")
    print(f"Wrote rules.json, sample_850.edi, sample_report.json, ambiguities.md to {out}/")
    return 0


def cmd_validate(args) -> int:
    from .schema import RulesFile
    from .validator import validate_document

    rules = RulesFile.model_validate_json(Path(args.rules).read_text()).model_dump(mode="json")
    report = validate_document(rules, Path(args.edi).read_text())
    for i in report.issues:
        print(f"{i.severity.upper():7} {i.code:22} {i.position or i.segment or '':8} {i.message}")
    print("VALID" if report.valid else f"INVALID ({len(report.errors)} errors)")
    return 0 if report.valid else 1


def main() -> int:
    p = argparse.ArgumentParser(prog="edi_onboarding")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("analyze", help="spec -> rules.json + sample 850 + ambiguities")
    a.add_argument("spec")
    a.add_argument("--out", default="out")
    a.add_argument("--partner")
    a.add_argument("--demo", action="store_true", help="replay canned Acme rules, no API key")
    a.set_defaults(fn=cmd_analyze)
    v = sub.add_parser("validate", help="check an EDI file against a rules.json")
    v.add_argument("rules")
    v.add_argument("edi")
    v.set_defaults(fn=cmd_validate)
    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
