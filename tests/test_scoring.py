import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from real2sim_score import score_packet
from real2sim_score.cli import main


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "synthetic"


class EvidenceScoringTests(unittest.TestCase):
    def test_synthetic_packet_keeps_unknown_credit_separate(self):
        result = score_packet(EXAMPLE / "packet.json")
        self.assertEqual(result["visual"]["score"], 47)
        self.assertEqual(result["visual"]["unknown_credit"], 1)
        self.assertEqual(result["visual"]["criteria"]["object_correctness"]["score"], 28)
        self.assertEqual(result["visual"]["criteria"]["layout"]["mask_iou"], 2 / 3)
        self.assertEqual(result["physics"]["score"], 37)
        self.assertEqual(result["physics"]["reproduction"]["match"], "mismatch")
        self.assertAlmostEqual(result["physics"]["feedback"]["unknown_credit"], 11.25)
        self.assertEqual(result["total_score"], 84)
        self.assertEqual(result["status"], "incomplete")

    def test_edited_render_fails_evidence_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            demo = Path(folder) / "demo"
            shutil.copytree(EXAMPLE, demo)
            candidate = demo / "candidate.ppm"
            candidate.write_bytes(candidate.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Evidence bytes changed"):
                score_packet(demo / "packet.json")

    def test_single_branch_remains_independently_scorable(self):
        with tempfile.TemporaryDirectory() as folder:
            demo = Path(folder) / "demo"
            shutil.copytree(EXAMPLE, demo)
            packet = demo / "packet.json"
            settings = json.loads(packet.read_text(encoding="utf-8"))
            del settings["visual"]
            packet.write_text(json.dumps(settings), encoding="utf-8")
            result = score_packet(packet)
            self.assertEqual(result["physics"]["score"], 37)
            self.assertIsNone(result["visual"])
            self.assertIsNone(result["total_score"])
            self.assertEqual(result["status"], "incomplete")

    def test_cli_prints_the_markdown_breakdown_and_writes_both_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "score"
            terminal = StringIO()
            with redirect_stdout(terminal):
                exit_code = main(["score", str(EXAMPLE / "packet.json"), "--output", str(output)])
            self.assertEqual(exit_code, 0)
            self.assertEqual(json.loads((output / "score.json").read_text(encoding="utf-8"))["total_score"], 84)
            markdown = (output / "score.md").read_text(encoding="utf-8")
            self.assertIn("84 / 100", markdown)
            self.assertIn("| Collision mesh |", markdown)
            self.assertIn("| Penetration and contact |", markdown)
            self.assertIn("| Joints and physical parameters |", markdown)
            lines = terminal.getvalue().splitlines()
            self.assertEqual(lines[0], "84 / 100 (incomplete)")
            markdown_rows = [
                " ".join(line.replace("|", " ").split())
                for line in markdown.splitlines() if line.startswith("|") and not line.startswith("| ---")
            ]
            self.assertEqual([" ".join(line.split()) for line in lines[2:-2]], markdown_rows)
            self.assertIn("score.md", lines[-1])
            self.assertIn("score.json", lines[-1])
