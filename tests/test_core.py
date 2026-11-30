"""Core tests: pure Python (no pydantic/anthropic/fastapi needed).
Run with:  python -m unittest discover -s tests -v
"""
import json
import unittest
from pathlib import Path

from edi_onboarding.extract import ExtractionError, extract_text
from edi_onboarding.generator import generate_sample
from edi_onboarding.validator import validate_document
from edi_onboarding.x12 import X12ParseError, parse_x12

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / "samples" / "acme_850_rules.json").read_text())


def codes(report):
    return {i.code for i in report.issues if i.severity == "error"}


class GeneratorValidatorRoundTrip(unittest.TestCase):
    def test_generated_sample_is_valid(self):
        report = validate_document(RULES, generate_sample(RULES))
        self.assertTrue(report.valid, report.to_dict())

    def test_sample_with_optional_segments_is_valid(self):
        report = validate_document(RULES, generate_sample(RULES, include_optional=True))
        self.assertTrue(report.valid, report.to_dict())

    def test_sample_contains_both_required_n1_qualifiers(self):
        sample = generate_sample(RULES)
        self.assertIn("N1*BY*", sample)
        self.assertIn("N1*ST*", sample)

    def test_isa_is_106_chars(self):
        _, segs = parse_x12(generate_sample(RULES))
        self.assertEqual(segs[0].id, "ISA")
        self.assertEqual(len(generate_sample(RULES).split("\n")[0]), 106)


class NegativeCases(unittest.TestCase):
    def setUp(self):
        self.good = generate_sample(RULES)

    def mutate(self, old, new):
        self.assertIn(old, self.good)
        return validate_document(RULES, self.good.replace(old, new))

    def test_missing_mandatory_segment(self):
        lines = [l for l in self.good.split("\n") if not l.startswith("CTT")]
        report = validate_document(RULES, "\n".join(lines))
        self.assertIn("MISSING_SEGMENT", codes(report))

    def test_missing_required_qualifier(self):
        lines = [l for l in self.good.split("\n") if not l.startswith("N1*ST")]
        report = validate_document(RULES, "\n".join(lines))
        self.assertIn("MISSING_QUALIFIER", codes(report))

    def test_invalid_code_value(self):
        self.assertIn("INVALID_CODE", codes(self.mutate("*EA~", "*XX~")))

    def test_invalid_qualifier(self):
        self.assertIn("INVALID_QUALIFIER", codes(self.mutate("N1*BY*", "N1*ZZ*")))

    def test_too_long(self):
        self.assertIn("TOO_LONG", codes(self.mutate("BEG*00*NE*TEST*", "BEG*00*NE*" + "P" * 23 + "*")))

    def test_bad_date_format(self):
        self.assertIn("BAD_FORMAT", codes(self.mutate("*20260101~", "*2026-01-01~")))

    def test_wrong_sender_id(self):
        self.assertIn("ENVELOPE_MISMATCH", codes(self.mutate("GS*PO*ACMERETAIL", "GS*PO*OTHERCO")))

    def test_wrong_segment_count(self):
        self.assertIn("SEGMENT_COUNT", codes(self.mutate("SE*", "SE*9")))

    def test_not_edi(self):
        report = validate_document(RULES, "hello world")
        self.assertIn("PARSE", codes(report))
        with self.assertRaises(X12ParseError):
            parse_x12("hello")


class Extraction(unittest.TestCase):
    def test_text(self):
        self.assertIn("ACME", extract_text((ROOT / "samples" / "acme_850_spec.txt").read_bytes(), "x.txt"))

    def test_empty(self):
        with self.assertRaises(ExtractionError):
            extract_text(b"   ", "x.txt")

    def test_pdf(self):
        pdf = ROOT / "samples" / "acme_850_spec.pdf"
        if not pdf.exists():
            self.skipTest("run samples/make_pdf.py first")
        text = extract_text(pdf.read_bytes(), pdf.name)
        self.assertIn("BEG03", text)


if __name__ == "__main__":
    unittest.main()
