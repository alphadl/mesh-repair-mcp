"""Build the small textured inspection part used by the README case."""

from pathlib import Path
import sys
import bpy


def make_part(target):
    if target.exists():
        raise FileExistsError(target)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    data = bpy.data.meshes.new("Tetrahedron")
    data.from_pydata(
        [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)],
        [],
        [(0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2)],
    )
    data.update()
    part = bpy.data.objects.new("Inspection part", data)
    bpy.context.collection.objects.link(part)
    for name in ("Base coat", "Marking"):
        data.materials.append(bpy.data.materials.new(name))
    uv = data.uv_layers.new(name="Print layout")
    for face in data.polygons:
        face.material_index = face.index % 2
        for index in face.loop_indices:
            uv.data[index].uv = (face.index / 4, data.loops[index].vertex_index / 4)
    bpy.ops.wm.save_as_mainfile(filepath=str(target.absolute()))


if __name__ == "__main__":
    make_part(Path(sys.argv[sys.argv.index("--") + 1]))
