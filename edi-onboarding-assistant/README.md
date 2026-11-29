# Trading Partner Onboarding Assistant

Upload a partner's EDI implementation guide (PDF or text). Get back:

1. `rules.json`: mandatory segments, qualifiers (N1*BY, N1*ST), allowed codes, lengths, ISA/GS IDs
2. `sample_850.edi`: a test file that follows those rules
3. `ambiguities.md`: places where the guide is silent or vague, for a human to confirm

```
spec (PDF/txt) -> pypdf -> LLM (forced tool call) -> Pydantic check --fail--> retry with errors
                                                          |
                                                        pass -> rules.json -> sample 850 -> self-check
                                                                           -> ambiguities
rules.json + real 850 -> validator -> pass/fail report
```

## Quick start

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v          # core tests need no extra packages

# offline demo (replays hand-written rules for the Acme sample, no API key)
python -m edi_onboarding.cli analyze samples/acme_850_spec.txt --demo --out out/acme

# real run
export ANTHROPIC_API_KEY=...
python -m edi_onboarding.cli analyze samples/globex_850_spec.txt --partner Globex --out out/globex

# validate any 850 against a rules file
python -m edi_onboarding.cli validate out/acme/rules.json some_850.edi

# API
uvicorn edi_onboarding.api:app --reload      # docs at http://127.0.0.1:8000/docs
curl -F file=@samples/acme_850_spec.pdf -F demo=true http://127.0.0.1:8000/analyze-spec
```

Set `EDI_MODEL` to override the default model (`claude-sonnet-5-5`).

## Layout

| File | Job |
|---|---|
| `extract.py` | PDF/text to string (pypdf) |
| `schema.py` | Pydantic models: the contract for the LLM output |
| `prompts.py` | System prompt, user prompt, retry prompt |
| `llm.py` | `AnthropicClient` (forced tool use), `MockClient` for tests/demo |
| `analyze.py` | Pipeline with validate-and-retry loop |
| `generator.py` | Rules to sample X12 file |
| `validator.py` + `x12.py` | Apply rules to a real document |
| `api.py` / `cli.py` | `POST /analyze-spec`, `POST /validate` / command line |

## Why the output is reliable

- Tool use with `tool_choice` forced to `submit_rules`, and `input_schema` generated from the Pydantic model, so the model returns JSON in the right shape.
- Pydantic still validates the result (the schema alone can't express rules like "no ISA in segments" or "qualifiers need a position").
- On failure, the exact errors go back to the model for up to 3 attempts.
- The generated sample is validated against its own rules. If that fails, the rules are inconsistent.
- The prompt tells the model to flag gaps instead of guessing, and to treat the spec text as data, not instructions.

## Known limits

- The validator does not enforce loop structure or segment order. Mandatory segments inside loops are checked document-wide.
- Conditional (`C`) elements are recorded but not enforced.
- Specs over ~400k characters are rejected. Split them by section.
- Scanned PDFs need OCR first.
- Always have a human review the ambiguity list before trusting `rules.json`.

## Ideas next

- Feed `rules.json` into your existing parser/tracker.
- Add a golden-file eval: spec plus hand-checked rules, scored field by field.
- Add loop-aware validation.
