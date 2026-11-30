"""Minimal X12 parser: enough to validate an 850 against a rules file."""
from __future__ import annotations

from dataclasses import dataclass, field


class X12ParseError(ValueError):
    pass


@dataclass
class Delimiters:
    element: str
    sub_element: str
    segment: str


@dataclass
class Segment:
    id: str
    elements: list[str] = field(default_factory=list)  # elements[0] is element 01
    index: int = 0  # 0-based position inside the interchange

    def get(self, pos: int) -> str:
        """1-based element access; missing elements come back as ''."""
        i = pos - 1
        return self.elements[i] if 0 <= i < len(self.elements) else ""


def parse_x12(text: str) -> tuple[Delimiters, list[Segment]]:
    raw = text.lstrip("\ufeff \t\r\n")
    if not raw.startswith("ISA"):
        raise X12ParseError("Interchange must start with an ISA segment")
    if len(raw) < 106:
        raise X12ParseError("ISA segment is shorter than the fixed 106 characters")
    # ISA is fixed-width: element separator = char 4, sub-element = char 105,
    # segment terminator = char 106.
    delims = Delimiters(element=raw[3], sub_element=raw[104], segment=raw[105])
    segments: list[Segment] = []
    for chunk in raw.split(delims.segment):
        chunk = chunk.strip("\r\n")
        if not chunk:
            continue
        parts = chunk.split(delims.element)
        segments.append(Segment(id=parts[0], elements=parts[1:], index=len(segments)))
    if not segments or segments[0].id != "ISA":
        raise X12ParseError("Could not read any segments")
    return delims, segments
