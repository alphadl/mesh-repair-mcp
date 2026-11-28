"""Exercise object-level material overrides and non-active scene membership."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agentic_mesh.blender import export_object, find_blender, import_object
from agentic_mesh.workspace import Workspace, WorkspaceError


BLENDER = find_blender()

SET_UP_SCENE = """
bpy.ops.wm.read_factory_settings(use_empty=True)
assembly = bpy.data.scenes.new("Assembly")
for name in ("Body", "Review group"):
    assembly.collection.children.link(bpy.data.collections.new(name))
mesh = bpy.data.meshes.new("Housing")
mesh.from_pydata([(0,0,0),(1,0,0),(0,1,0),(0,0,1)], [],
                 [(0,1,2),(0,3,1),(0,2,3),(1,3,2)])
mesh.update()
part = bpy.data.objects.new("Painted housing", mesh)
for collection in assembly.collection.children:
    collection.objects.link(part)
mesh.materials.append(bpy.data.materials.new("Default material"))
slot = part.material_slots[0]
slot.link = "OBJECT"
slot.material = bpy.data.materials.new("Paint override")
bpy.ops.wm.save_as_mainfile(filepath=str(path))
"""

INSPECT_DELIVERY = """
bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
inventory = {}
for obj in bpy.data.objects:
    if obj.type == "MESH":
        inventory[obj.name] = {
            "collections": sorted(c.name for c in obj.users_collection),
            "scenes": sorted(s.name for s in obj.users_scene),
            "materials": [s.material.name for s in obj.material_slots],
        }
path.with_suffix(".json").write_text(json.dumps(inventory))
"""


def run_scene_script(script, path):
    setup = (
        "import bpy, json\nfrom pathlib import Path\npath = Path("
        + repr(str(path))
        + ")\n"
    )
    subprocess.run(
        [
            BLENDER,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python-expr",
            setup + script,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )


class BlenderDiscoveryTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "executable symlink fixture")
    def test_path_and_configured_launchers_resolve_to_bundle_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / "Blender.app/Contents/MacOS/Blender"
            binary.parent.mkdir(parents=True)
            binary.touch(mode=0o755)
            launcher = root / "blender"
            launcher.symlink_to(binary)
            for configured in ("", str(launcher), "blender"):
                with self.subTest(configured=configured), patch.dict(
                    os.environ, {"PATH": directory, "AGENTIC_MESH_BLENDER": configured}
                ):
                    self.assertEqual(find_blender(), str(binary.resolve()))


@unittest.skipUnless(BLENDER, "requires a Blender executable")
class BlenderObjectContracts(unittest.TestCase):
    def test_secondary_scene_and_object_material_on_reopened_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "original.blend", root / "candidate.blend"
            run_scene_script(SET_UP_SCENE, source)
            desk = Workspace(root / "workspace")
            sid = import_object(desk, source, "Painted housing")["session_id"]
            candidate = desk.propose(sid, "orient")
            desk.accept(sid, candidate["candidate_id"])
            with self.assertRaises(WorkspaceError) as stale:
                export_object(desk, sid, output, accept_review=True, expected_version=0)
            self.assertEqual(stale.exception.code, "stale_version")
            self.assertFalse(output.exists())
            copy = export_object(
                desk, sid, output, accept_review=True, expected_version=1
            )
            run_scene_script(INSPECT_DELIVERY, output)
            saved = json.loads(output.with_suffix(".json").read_text())
            original = saved["Painted housing"]
            self.assertEqual(original["collections"], ["Body", "Review group"])
            self.assertEqual(original["scenes"], ["Assembly"])
            self.assertEqual(original["materials"], ["Paint override"])
            self.assertEqual(saved[copy["object_name"]], original)
            self.assertEqual(copy["materials"], original["materials"])
            self.assertEqual(copy["scenes"], original["scenes"])
