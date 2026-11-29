"""Pipeline tests: need pydantic (pip install -r requirements.txt). Skipped otherwise.
They use MockClient, so no API key or network is needed.
"""
import copy
import json
import unittest
from pathlib import Path

try:
    import pydantic  # noqa: F401
    HAVE_PYDANTIC = True
except ImportError:
    HAVE_PYDANTIC = False

ROOT = Path(__file__).resolve().parent.parent
GOOD = json.loads((ROOT / "samples" / "acme_850_rules.json").read_text())


@unittest.skipUnless(HAVE_PYDANTIC, "pydantic not installed")
class Pipeline(unittest.TestCase):
    def test_golden_rules_pass_schema(self):
        from edi_onboarding.schema import RulesFile
        rules = RulesFile.model_validate(GOOD)
        self.assertEqual(rules.transaction_set, "850")
        self.assertEqual(len(rules.ambiguities), 4)

    def test_happy_path_one_attempt(self):
        from edi_onboarding.analyze import analyze_spec
        from edi_onboarding.llm import MockClient
        res = analyze_spec("spec text", MockClient([GOOD]))
        self.assertEqual(res.attempts, 1)
        self.assertTrue(res.sample_report.valid)

    def test_retry_after_invalid_json(self):
        from edi_onboarding.analyze import analyze_spec
        from edi_onboarding.llm import MockClient
        bad = copy.deepcopy(GOOD)
        bad["segments"].append({"id": "ISA", "name": "oops", "requirement": "M"})  # envelope segment
        llm = MockClient([bad, GOOD])
        res = analyze_spec("spec text", llm)
        self.assertEqual(res.attempts, 2)
        retry_msg = llm.calls[1]["messages"][-1]["content"]
        self.assertIn("envelope segments", retry_msg)

    def test_gives_up_after_max_attempts(self):
        from edi_onboarding.analyze import SpecAnalysisError, analyze_spec
        from edi_onboarding.llm import MockClient
        with self.assertRaises(SpecAnalysisError) as ctx:
            analyze_spec("spec text", MockClient([{"transaction_set": "850"}]), max_attempts=2)
        self.assertTrue(ctx.exception.errors)

    def test_qualifiers_require_position(self):
        from pydantic import ValidationError
        from edi_onboarding.schema import SegmentRule
        with self.assertRaises(ValidationError):
            SegmentRule(id="N1", name="Name", requirement="M", required_qualifiers=["BY"])


@unittest.skipUnless(HAVE_PYDANTIC, "pydantic not installed")
class Api(unittest.TestCase):
    def test_analyze_endpoint_demo(self):
        try:
            from fastapi.testclient import TestClient
            from edi_onboarding.api import app
        except ImportError:
            self.skipTest("fastapi/httpx/python-multipart not installed")
        client = TestClient(app)
        spec = (ROOT / "samples" / "acme_850_spec.txt").read_bytes()
        r = client.post("/analyze-spec", files={"file": ("acme.txt", spec)}, data={"demo": "true"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["sample_validation"]["valid"])
        self.assertEqual(body["ambiguity_count"], 4)
        r2 = client.post("/validate", json={"rules": body["rules"], "edi": body["sample_edi"]})
        self.assertTrue(r2.json()["valid"])


if __name__ == "__main__":
    unittest.main()
