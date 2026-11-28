import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from experiments.design import CONDITIONS, make_cases, make_prompt, read_jsonl, write_jsonl
from experiments.evaluate import score, classify
from experiments.run_experiment import run
from experiments.analyze import analyze


class ExperimentTests(unittest.TestCase):
    def test_design(self):
        cases = list(make_cases())
        self.assertEqual(len(cases), 200)
        self.assertEqual(len({c['case_id'] for c in cases}), 200)
        for c in cases:
            self.assertEqual(len(set([c['target']] + c['distractors'])), 81)
            for cond, (n, pos) in CONDITIONS.items():
                lines = make_prompt(c, cond).split('РЕЕСТР:\n')[1].split('\n\nВОПРОС:')[0].splitlines()
                index = {'start': 0, 'middle': n//2, 'end': n-1}[pos]
                self.assertEqual(len(lines), n)
                self.assertEqual(lines.pop(index), c['target'])
                self.assertEqual(lines, c['distractors'][:n-1])

    def test_score(self):
        for text, kind, value in [(' 123456\n', 'correct', 1), ('Код: 123456', 'format', 0),
                                  ('123457', 'wrong_code', 0), ('123456 123457', 'multiple_codes', 0),
                                  ('', 'empty', 0), ('не знаю', 'other', 0)]:
            record = {'expected':'123456', 'answer':text}
            self.assertEqual(classify(record), kind)
            self.assertEqual(score(record)['score'], value)

    def test_resume_and_analysis_with_mock(self):
        # Только изолированная тестовая фикстура, не экспериментальные данные.
        calls = []
        def mock_request(base, endpoint, payload=None, timeout=600):
            if endpoint == '/api/tags':
                return {'models':[{'name':'qwen2.5:3b','digest':'mock-test-only'}]}
            if endpoint == '/api/version':
                return {'version':'mock-test-only'}
            calls.append(payload)
            return {'response':'000000', 'done':True, 'prompt_eval_count':100}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_jsonl(root/'data/cases.jsonl', list(make_cases()))
            with patch('experiments.run_experiment.request', side_effect=mock_request), contextlib.redirect_stdout(io.StringIO()):
                run(root, 'http://mock.invalid', 1, 1)
                run(root, 'http://mock.invalid', 2, 1)
                run(root, 'http://mock.invalid', 2, 1)
            self.assertEqual(len(calls), 12)
            rows = read_jsonl(root/'data/responses.jsonl')
            traces = read_jsonl(root/'data/traces.jsonl')
            self.assertEqual(len(rows), len(traces))
            result = analyze(rows,traces)
            self.assertEqual(result['n'],12)
            self.assertEqual(result['effects']['delta']['n'],2)
            self.assertEqual(result['accuracy'],0)
            self.assertFalse(result['complete'])


if __name__ == '__main__':
    unittest.main()
