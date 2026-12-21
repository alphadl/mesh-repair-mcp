"""Exercise the installed launcher from a temporary send directory."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class ViewerTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("solidcraft-cli"), "SolidCraft CLI is optional")
    def test_design_copies(self):
        example = Path(__file__).resolve().parent.parent
        drawing = example.parent / "cad" / "plate.json"
        cli = Path(shutil.which("solidcraft-cli")).absolute()
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root).resolve()
            for pitch, code in [(40.08, 1), (40, 0)]:
                design = folder / f"test {pitch}.sc"
                subprocess.run([str(cli), "run", str(example / "build.json"), "--param",
                                f"pitch={pitch} mm", "--save", str(design), "--quiet"], check=True)
                before = design.read_bytes()
                args = ["mesh-repair-view", "--no-open", f"--out-dir={folder}",
                        f"--solidcraft={cli}", f"--contract={drawing}", str(design)]
                run = subprocess.run(args, capture_output=True, text=True, cwd=folder)
                self.assertEqual(run.returncode, code, run.stderr)
                self.assertEqual(before, design.read_bytes())
                path = Path(run.stdout.strip()).with_suffix(".json")
                report = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(Path(report["input_path"]).parent, path.parent)
                self.assertTrue(Path(report["input_path"]).is_file())
                self.assertAlmostEqual(report["checks"]["holes"]["measured_spacing"], pitch, places=4)
            # A JSON command file renamed to .sc must never be run.
            design.write_text('{"commands":[]}', encoding="utf-8")
            self.assertEqual(subprocess.run(args, capture_output=True, cwd=folder).returncode, 2)
            self.assertEqual((folder / "mesh-check.txt").read_text().splitlines()[1], "error")

    def test_sends(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root).resolve()
            out = folder / "reports here"
            viewer = shutil.which("mesh-repair-view")
            self.assertIsNotNone(viewer, "Install the desktop package in the active environment")
            subprocess.run(
                ["mesh-repair", "cad-demo", "--out", str(folder / "samples")],
                cwd=folder, check=True, stdout=subprocess.DEVNULL,
            )
            samples = folder / "samples"
            contract = samples / "plate.json"
            limited = folder / "limit.json"
            limited.write_text('{"max_tests": 1}', encoding="utf-8")
            part = samples / ("-A & B.stl" if os.name == "nt" else "-A <B> & Ω.stl")
            shutil.copyfile(samples / "nominal.stl", part)
            before = part.read_bytes()

            def send(path, drawing, code, expected):
                args = [viewer, "--no-open", f"--out-dir={out}"]
                if drawing:
                    args.append(f"--contract={drawing}")
                result = subprocess.run(args + [str(path)], cwd=folder, capture_output=True, text=True)
                self.assertEqual(result.returncode, code, result.stderr)
                html = Path(result.stdout.strip())
                self.assertEqual(html.parent.parent, out)
                report = json.loads(html.with_suffix(".json").read_text(encoding="utf-8"))
                self.assertEqual(report["status"], expected)
                lines = (out / "mesh-check.txt").read_bytes().decode("ascii").split("\n")
                self.assertEqual(lines[:2], ["MESH-CHECK/1", expected])
                self.assertEqual(lines[4:], [""])
                self.assertLessEqual(len(lines[3]), 512)
                self.assertIn("Run=" + html.parent.name, lines[3])
                self.assertNotIn(str(folder), lines[3])
                if expected == "error":
                    self.assertIn("Open report.html", lines[3])
                else:
                    self.assertIn("Mesh=" + report["fingerprint"][:12], lines[3])
                    self.assertIn(f"Triangles={report['topology']['num_faces']}", lines[3])
                    self.assertIn(f"Open edges={report['topology']['boundary_edges']}", lines[3])
                if drawing == contract and expected in ("ready", "failed"):
                    self.assertIn("Spacing=", lines[3])
                    self.assertIn("Abs. error=", lines[3])
                    self.assertIn("Tolerance=", lines[3])
                    self.assertIn("Hole 1=XY (", lines[3])
                    self.assertIn("Hole 2=XY (", lines[3])
                return html.read_text(encoding="utf-8")

            self.assertIn("&amp;", send(part, contract, 0, "ready"))
            self.assertIn("40.5", send(samples / "offset.stl", contract, 1, "failed"))
            self.assertIn("Geometry only", send(samples / "offset.stl", None, 0, "ready"))
            send(part, limited, 3, "needs_review")
            send(part, None, 0, "ready")
            send(samples / "absent.stl", contract, 2, "error")
            self.assertEqual(part.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
