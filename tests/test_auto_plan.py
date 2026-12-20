"""Plan first, inspect the saved revision, and never weaken the drawing."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agentic_mesh.interfaces import main, StdioSession
from agentic_mesh.plate_demo import plate, write_stl
from agentic_mesh.plate_loop import run_plate_loop
from agentic_mesh.workspace import Workspace
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.plans import make_plan

REQUEST = "60×40×6 毫米安装板，两个直径 5 毫米的通孔，孔心 (-20,0) 和 (20,0) 毫米，孔距 40 毫米，公差 ±0.05 毫米。"


class PlateLoop(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.plan = make_plan(REQUEST)["plan"]

    def cli(self, *args):
        with redirect_stdout(StringIO()) as stream:
            code = main([str(a) for a in args])
        return code, json.loads(stream.getvalue())

    def test_cli_fixes_model_parameters_with_identical_plan(self):
        path = self.root / "要求.json"
        code, result = self.cli("plan", REQUEST, "--out", path)
        self.assertEqual((code, result), (0, {"status": "planned", "plan": self.plan}))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), self.plan)
        self.assertEqual(self.cli("plan", REQUEST, "--out", path)[0], 2)
        original = path.read_bytes()
        work = self.root / "loop"
        code, trace = self.cli(
            "plate-loop",
            "--plan",
            path,
            "--expect-plan-id",
            self.plan["id"],
            "--right-x",
            20.5,
            "--out",
            work,
            "--lang",
            "zh",
        )
        self.assertEqual(code, 0, trace)
        self.assertEqual([r["status"] for r in trace["rounds"]], ["failed", "ready"])
        for row, expected in zip(trace["rounds"], [40.50, 40]):
            self.assertAlmostEqual(row["spacing_mm"], expected, places=4)
            self.assertEqual(row["plan_id"], self.plan["id"])
            page = work / row["report"]
            self.assertIn("实测孔中心距", page.read_text(encoding="utf-8"))
            data = json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))
            self.assertEqual(data["acceptance"], self.plan["acceptance"])
            self.assertEqual(data["operations"], [])
            self.assertIsNone(data["output_path"])
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(trace["output_path"], str(work / "v2/plate.stl"))
        self.assertNotEqual(
            (work / "v1/plate.scad").read_bytes(), (work / "v2/plate.scad").read_bytes()
        )
        self.assertEqual(
            self.cli("check", work / "v1/plate.stl", "--plan", path, "--json")[0], 1
        )
        self.assertEqual(
            self.cli("auto", trace["output_path"], "--requirements", REQUEST, "--json")[
                0
            ],
            0,
        )
        self.assertEqual(self.cli("plate-loop", "--plan", path, "--out", work)[0], 2)

    def test_clarification_precedes_mesh_io(self):
        absent = self.root / "absent.stl"
        for command in ("auto", "check"):
            code, reply = self.cli(
                command, absent, "--requirements", "请随便修一下", "--json"
            )
            self.assertEqual((code, reply["status"]), (3, "needs_review"))
            self.assertTrue(reply["questions"])
        self.assertEqual(
            self.cli("plan", "60x40x6", "--out", self.root / "ambiguous.json")[0], 3
        )
        self.assertEqual(list(self.root.iterdir()), [])

    def test_refuse_changed_or_replaced_drawing(self):
        other = make_plan(REQUEST.replace("0.05", "0.9"))["plan"]
        forged = deepcopy(self.plan)
        forged["acceptance"]["expected_hole_spacing"]["tolerance"] = 10
        for kwargs in [
            {"plan": forged},
            {"plan": other, "expected_plan_id": self.plan["id"]},
            {"plan": self.plan, "profile": "surface"},
            {"plan": self.plan, "acceptance": {}},
            {"expected_plan_id": self.plan["id"]},
            {"requirements": REQUEST, "plan": self.plan},
        ]:
            for fn in (auto_repair, mesh_check):
                with self.assertRaises(ValueError):
                    fn(self.root / "missing.stl", **kwargs)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_pass_on_unresponsive_exporter(self):
        def stale(engine, folder, size, parameters):
            file = folder / "stale.stl"
            write_stl(file, plate(dx=0.5))
            return file

        with patch("agentic_mesh.plate_loop._export", stale):
            r = run_plate_loop(self.plan, self.root / "retry", right_x=20.5)
        self.assertEqual(len(r["rounds"]), 2)
        self.assertEqual(r["status"], "failed")
        self.assertIsNone(r["output_path"])

    def test_pitch_violation_with_both_centers_in_tolerance(self):
        r = run_plate_loop(
            self.plan,
            self.root / "coupled",
            initial={"centers": [[-20.04, 0], [20.04, 0]], "diameters": [5, 5]},
        )
        self.assertAlmostEqual(r["rounds"][0]["spacing_mm"], 40.08, places=4)
        self.assertEqual(r["rounds"][0]["status"], "failed")
        self.assertEqual(r["status"], "ready")
        self.assertEqual(len(r["rounds"]), 2)

    def test_new_dimensions_and_wrong_bore_diameter(self):
        plan = make_plan(REQUEST.replace("60×40×6", "72×32×8"))["plan"]
        source = {"centers": [[-20, 0], [20, 0]], "diameters": [5, 4]}
        r = run_plate_loop(plan, self.root / "different", initial=source)
        self.assertEqual(source["diameters"], [5, 4])
        self.assertEqual(
            r["rounds"][0]["changes_requested"][0]["parameter"], "diameter"
        )
        self.assertEqual(r["status"], "ready")
        with self.assertRaises(ValueError):
            run_plate_loop(plan, self.root / "invalid", right_x=float("nan"))
        self.assertFalse((self.root / "invalid").exists())

    def test_plan_and_recheck_through_isolated_worker(self):
        session = StdioSession(
            Workspace(self.root / "work"), auto=True, project_dir=self.root
        )

        def request(method, **params):
            return session.handle(
                {"jsonrpc": "2.0", "method": method, "id": 1, "params": params}
            )

        request(
            "initialize",
            protocolVersion="2025-06-18",
            capabilities={},
            clientInfo={"name": "test", "version": "1"},
        )
        session.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})

        def call(tool, **args):
            return request("tools/call", name=tool, arguments=args)["result"]

        reply = call("mesh_check", requirements=REQUEST)
        self.assertFalse(reply["isError"], reply)
        frozen = reply["structuredContent"]["plan"]
        self.assertEqual(frozen, self.plan)
        write_stl(self.root / "part.stl", plate(dx=0.5))
        args = dict(input_path="part.stl", plan=frozen, expected_plan_id=frozen["id"])
        blocked = call("mesh_auto_repair", **args, mode="inspect")["structuredContent"]
        self.assertEqual(blocked["status"], "failed")
        self.assertEqual(blocked["cad_corrections"][0]["target"], [20, 0])
        frozen["acceptance"]["expected_holes"][1]["center"][0] = 20.5
        self.assertTrue(call("mesh_check", **args)["isError"])
