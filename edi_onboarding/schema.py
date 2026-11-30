"""Step 3a: the contract the LLM must satisfy. Pydantic v2."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

Requirement = Literal["M", "O", "C"]  # mandatory / optional / conditional
DataType = Literal["AN", "ID", "N0", "R", "DT", "TM"]
ENVELOPE_SEGMENTS = {"ISA", "GS", "GE", "IEA", "ST", "SE"}


class Envelope(BaseModel):
    isa_sender_qualifier: Optional[str] = Field(None, description="ISA05, e.g. ZZ")
    isa_sender_id: Optional[str] = Field(None, description="ISA06")
    isa_receiver_qualifier: Optional[str] = Field(None, description="ISA07")
    isa_receiver_id: Optional[str] = Field(None, description="ISA08")
    gs_sender_id: Optional[str] = Field(None, description="GS02")
    gs_receiver_id: Optional[str] = Field(None, description="GS03")
    x12_version: Optional[str] = Field(None, description="GS08, e.g. 004010")
    element_separator: str = "*"
    segment_terminator: str = "~"
    sub_element_separator: str = ">"


class ElementRule(BaseModel):
    position: int = Field(ge=1, description="1-based: PO1-04 is segment PO1, position 4")
    name: str
    requirement: Requirement
    data_type: DataType = "AN"
    min_length: Optional[int] = Field(None, ge=0)
    max_length: Optional[int] = Field(None, ge=1)
    allowed_values: list[str] = Field(default_factory=list, description="Exact code values from the guide; empty if unrestricted")
    source_note: Optional[str] = Field(None, description="Section/page where the guide states this")

    @model_validator(mode="after")
    def _lengths_consistent(self):
        if self.min_length is not None and self.max_length is not None and self.min_length > self.max_length:
            raise ValueError(f"min_length {self.min_length} > max_length {self.max_length} for element {self.position}")
        return self


class SegmentRule(BaseModel):
    id: str = Field(pattern=r"^[A-Z0-9]{2,3}$")
    name: str
    requirement: Requirement
    max_use: Optional[int] = Field(None, ge=1)
    loop: Optional[str] = Field(None, description="Loop name if the segment sits in a loop, e.g. N1, PO1")
    qualifier_position: Optional[int] = Field(None, ge=1, description="Element that selects the variant, e.g. 1 for N101")
    required_qualifiers: list[str] = Field(default_factory=list, description="Qualifier values that MUST appear, e.g. BY and ST for N1")
    allowed_qualifiers: list[str] = Field(default_factory=list, description="Extra optional qualifier values, e.g. VN")
    elements: list[ElementRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def _qualifiers_need_position(self):
        if (self.required_qualifiers or self.allowed_qualifiers) and self.qualifier_position is None:
            raise ValueError(f"segment {self.id} lists qualifiers but has no qualifier_position")
        positions = [e.position for e in self.elements]
        if len(positions) != len(set(positions)):
            raise ValueError(f"segment {self.id} has duplicate element positions")
        return self


class Ambiguity(BaseModel):
    location: str = Field(description="e.g. 'PO1-04' or 'N1 loop'")
    question: str = Field(description="What a human needs to confirm with the partner")
    severity: Literal["low", "medium", "high"] = "medium"
    assumed_in_rules: Optional[str] = Field(None, description="What the rules file assumes meanwhile")


class RulesFile(BaseModel):
    schema_version: str = "1.0"
    transaction_set: str = Field(pattern=r"^\d{3}$", description="e.g. 850")
    partner_name: Optional[str] = None
    envelope: Envelope = Field(default_factory=Envelope)
    segments: list[SegmentRule] = Field(min_length=1, description="Body segments in guide order; no ISA/GS/ST/SE/GE/IEA")
    ambiguities: list[Ambiguity] = Field(default_factory=list)

    @model_validator(mode="after")
    def _no_envelope_segments(self):
        bad = sorted({s.id for s in self.segments} & ENVELOPE_SEGMENTS)
        if bad:
            raise ValueError(f"envelope segments {bad} belong in 'envelope', not in 'segments'")
        return self
