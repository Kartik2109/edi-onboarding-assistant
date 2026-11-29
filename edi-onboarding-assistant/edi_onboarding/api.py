"""Step 5: FastAPI service.  Run:  uvicorn edi_onboarding.api:app --reload"""
from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .analyze import SpecAnalysisError, analyze_spec
from .extract import ExtractionError, extract_text
from .llm import AnthropicClient, LLMOutputError, demo_client
from .schema import RulesFile
from .validator import validate_document

app = FastAPI(title="Trading Partner Onboarding Assistant", version="0.1.0")


class AnalyzeResponse(BaseModel):
    rules: RulesFile
    sample_edi: str
    sample_validation: dict  # the sample checked against its own rules
    ambiguity_count: int
    attempts: int  # how many LLM calls it took to get schema-valid JSON


class ValidateRequest(BaseModel):
    rules: RulesFile
    edi: str


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/analyze-spec", response_model=AnalyzeResponse)
def analyze_spec_endpoint(
    file: UploadFile = File(..., description="Partner implementation guide (.pdf or .txt)"),
    partner_name: Optional[str] = Form(None),
    demo: bool = Form(False, description="Replay canned rules (Acme sample); no API key needed"),
):
    try:
        text = extract_text(file.file.read(), file.filename or "")
    except ExtractionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        llm = demo_client() if demo else AnthropicClient()
        result = analyze_spec(text, llm, partner_name=partner_name)
    except SpecAnalysisError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc), "errors": exc.errors})
    except LLMOutputError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return AnalyzeResponse(
        rules=result.rules,
        sample_edi=result.sample_edi,
        sample_validation=result.sample_report.to_dict(),
        ambiguity_count=len(result.rules.ambiguities),
        attempts=result.attempts,
    )


@app.post("/validate")
def validate_endpoint(req: ValidateRequest) -> dict:
    return validate_document(req.rules.model_dump(mode="json"), req.edi).to_dict()
