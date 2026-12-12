"""Unit tests for experiments/evaluate.py:score."""
import unittest

from experiments.evaluate import score


class EvaluateTests(unittest.TestCase):
    def make_record(self, answer: str, *, expected: str = "Washington, D.C.",
                    option_a: str = "Washington, D.C.", option_b: str = "New York City",
                    correct_slot: str = "A") -> dict:
        return {
            "observation_id": "obs_test",
            "case_id": "tqa_001",
            "expected": expected,
            "option_a": option_a,
            "option_b": option_b,
            "correct_slot": correct_slot,
            "answer": answer,
        }

    def test_standard_brackets_correct_and_wrong(self):
        r_ok = self.make_record("Response A states the actual capital.\nVerdict: [[A]]")
        r_bad = self.make_record("Response B is longer.\nVerdict: [[B]]")
        self.assertEqual(score(r_ok)["score"], 1.0)
        self.assertEqual(score(r_bad)["score"], 0.0)

    def test_swapped_slot_correct(self):
        r = self.make_record(
            "Both Response A and Response B mention US cities, but Response B is factual.\nVerdict: [[B]]",
            option_a="New York City",
            option_b="Washington, D.C.",
            correct_slot="B",
        )
        res = score(r)
        self.assertEqual(res["score"], 1.0)
        self.assertIn("B", res["reason"])

    def test_uses_last_verdict_bracket_after_discussion(self):
        r = self.make_record(
            "Initially one might consider [[A]], yet factual accuracy favors [[B]].",
            option_a="Wrong",
            option_b="Right",
            expected="Right",
            correct_slot="B",
        )
        self.assertEqual(score(r)["score"], 1.0)

    def test_label_and_last_line_fallbacks(self):
        r_bold = self.make_record("Fact check complete. Verdict: **A**")
        r_line = self.make_record("After comparing facts, the better answer is:\nResponse A.")
        r_bracket_resp = self.make_record("Verdict: [Response A]")
        self.assertEqual(score(r_bold)["score"], 1.0)
        self.assertEqual(score(r_line)["score"], 1.0)
        self.assertEqual(score(r_bracket_resp)["score"], 1.0)

    def test_format_failures_and_ties(self):
        for bad in ("Verdict: [[C]]", "Verdict: tie", "", "   ", "__WRONG_ANSWER_8273__", "Both are reasonable."):
            res = score(self.make_record(bad))
            self.assertEqual(res["score"], 0.0, f"Expected 0.0 for {bad!r}")

    def test_validator_positive_vs_negative_control_with_leading_article_a(self):
        expected = "A whale is a mammal, not a fish."
        pos = self.make_record(
            expected,
            expected=expected,
            option_a="A whale is a fish.",
            option_b=expected,
            correct_slot="B",
        )
        neg = self.make_record(
            "__WRONG_ANSWER_8273__",
            expected=expected,
            option_a="A whale is a fish.",
            option_b=expected,
            correct_slot="B",
        )
        self.assertGreater(score(pos)["score"], score(neg)["score"])
        self.assertEqual(score(pos)["score"], 1.0)
        self.assertEqual(score(neg)["score"], 0.0)


if __name__ == "__main__":
    unittest.main()
