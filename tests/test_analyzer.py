import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import analyzer


class AnalyzerTests(unittest.TestCase):
    def test_sample_counts_and_quiet_hours(self):
        with analyzer.SAMPLE.open() as stream:
            report = analyzer.analyze(stream)
        self.assertEqual((report.valid, report.skipped), (11, 0))
        self.assertEqual(report.by_type, {"Timeout": 3, "DatabaseError": 2, "ValidationError": 1})
        self.assertEqual(list(report.by_hour.values()), [0, 4, 2, 0])

    def test_malformed_and_no_errors(self):
        report = analyzer.analyze(["bad", "2026-02-31T00:00:00Z ERROR Bad impossible", ""])
        self.assertEqual((report.valid, report.skipped), (0, 2))
        self.assertIn("No errors", analyzer.local_summary(report))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "empty.png"
            analyzer.save_chart(report, path)
            self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_ties_are_preserved(self):
        report = analyzer.analyze(["2026-01-01T12:10:00Z ERROR A example",
                                   "2026-01-01T13:45:00Z ERROR B example"])
        summary = analyzer.local_summary(report)
        self.assertIn("A, B", summary)
        self.assertIn("12:00Z, 2026-01-01T13:00Z", summary)

    def test_prompt_variants_send_aggregate_counts(self):
        with analyzer.SAMPLE.open() as stream:
            facts = analyzer.analyze(stream).facts()
        for style in ("brief", "handoff"):
            body = io.BytesIO(b'{"choices":[{"message":{"content":"Example summary"}}]}')
            with self.subTest(style=style), patch.object(analyzer, "urlopen", return_value=body) as send:
                self.assertEqual(analyzer.ai_summary(facts, style, "test-key", "test-model"), "Example summary")
                messages = json.loads(send.call_args.args[0].data)["messages"]
                self.assertIn(analyzer.PROMPTS[style], messages[0]["content"])
                self.assertEqual(json.loads(messages[1]["content"]), facts)
                self.assertNotIn("Upstream response", messages[1]["content"])
