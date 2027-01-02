"""Portable exact-index topology diagnostics and conservative cleanup.

Inspection includes bounded triangle clipping. Partial negatives stay unknown.
"""

from __future__ import annotations
from collections import defaultdict, deque
import math
import numpy as np
from ..models import MeshData


def _valid_faces(mesh):
    v, f = mesh.vertices, mesh.faces
    first, second = v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]
    # A large neighboring object must not turn a legitimate small part into a
    # degenerate face. Normalize per triangle, not by the asset bounding box.
    scale = np.maximum(np.max(np.abs(first), axis=1), np.max(np.abs(second), axis=1))
    divisor = np.where(scale > 0, scale, 1)[:, None]
    cross = np.cross(first / divisor, second / divisor)
    nonzero = np.any(cross != 0, axis=1)
    return (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0]) & nonzero


def _topology(faces):
    """Edge incidence, face orientation constraints and face-connected components."""
    edges = defaultdict(list)
    links = defaultdict(list)
    for i, face in enumerate(faces):
        a, b, c = map(int, face)
        for u, v in ((a, b), (b, c), (c, a)):
            edges[min(u, v), max(u, v)].append((i, 1 if u < v else -1))
        links[a].append((b, c))
        links[b].append((c, a))
        links[c].append((a, b))
    neighbors = [[] for _ in faces]
    for incident in edges.values():
        if len(incident) == 2:
            (a, sa), (b, sb) = incident
            neighbors[a].append((b, sa == sb))
            neighbors[b].append((a, sa == sb))
    flips, components, conflicts = {}, [], False
    for start in range(len(faces)):
        if start in flips:
            continue
        flips[start] = False
        queue = deque([start])
        component = []
        while queue:
            cur = queue.popleft()
            component.append(cur)
            for nxt, toggle in neighbors[cur]:
                desired = flips[cur] ^ toggle
                if nxt in flips:
                    conflicts |= flips[nxt] != desired
                else:
                    flips[nxt] = desired
                    queue.append(nxt)
        components.append(component)
    return edges, links, flips, components, conflicts


def _bad_vertex_links(links):
    bad = 0
    for pairs in links.values():
        adjacency = defaultdict(list)
        for a, b in pairs:
            adjacency[a].append(b)
            adjacency[b].append(a)
        degrees = [len(v) for v in adjacency.values()]
        if any(d > 2 for d in degrees) or sum(d == 1 for d in degrees) not in (0, 2):
            bad += 1
            continue
        visited = set()
        stack = [next(iter(adjacency))]
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(adjacency[cur])
        bad += len(visited) != len(adjacency)
    return int(bad)


def intersection_fields(result):
    """Retain a bounded witness even when verification has a larger pair budget."""
    complete = result["coverage"] == "complete_float" and result["search_complete"]
    hit = result["violation_count_at_least"] > 0
    details = {key: result[key] for key in (
        "coverage", "search_complete", "budget_exhausted", "budget", "tolerance",
        "coverage_reasons", "tested_pairs", "candidate_count", "uncertain_pairs",
        "violation_count_at_least", "broadphase_pairs_examined", "broadphase",
    ) if key in result}
    details.update(
        status="fail" if hit else "pass" if complete else "unknown",
        face_index_base=0,
        pairs=[{k: pair[k] for k in ("faces", "vertex_indices", "relation", "violation", "uncertain")
                if k in pair} for pair in result["pairs"][:8]],
        truncated=result["truncated"] or len(result["pairs"]) > 8,
    )
    return {
        "self_intersection": True if hit else False if complete else None,
        "self_intersection_verified": bool(complete),
        "self_intersection_check": result["method"],
        "self_intersection_details": details,
        "limitations": list(result["limitations"]) + [
            "Only triangles of this mesh are compared. Other objects are outside this check."
        ],
    }


class NumpyBackend:
    name = "numpy"
    supported_actions = ("clean", "orient", "remove_loose_geometry")

    def inspect(self, mesh):
        from ..verification import triangle_intersections

        report = self.inspect_topology(mesh)
        result = triangle_intersections(
            mesh, max_pairs=8, max_tests=4096, max_broadphase_tests=250000
        )
        report.update(intersection_fields(result))
        return report

    def inspect_topology(self, mesh):
        v, f = mesh.vertices, mesh.faces
        valid = _valid_faces(mesh)
        edges, links, flips, face_components, conflicts = _topology(f[valid])
        # Components use vertex adjacency, unlike orientation patches above.
        parent = list(range(len(v)))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for a, b in edges:
            ra, rb = root(a), root(b)
            if ra != rb:
                parent[rb] = ra
        used = np.unique(f)
        components = len({root(int(i)) for i in np.unique(f[valid])})
        boundary = sum(len(x) == 1 for x in edges.values())
        non_manifold = sum(len(x) > 2 for x in edges.values())
        bad_vertices = _bad_vertex_links(links)
        duplicate_faces = len(f) - len(np.unique(np.sort(f, axis=1), axis=0))
        duplicates = len(v) - len(np.unique(v, axis=0))
        consistent = all(len(x) != 2 or x[0][1] != x[1][1] for x in edges.values())
        volume = None
        inward_components = 0
        non_closed_faces = {
            face
            for incident in edges.values()
            if len(incident) != 2
            for face, _ in incident
        }
        component_volumes = []
        if not conflicts and not non_manifold:
            valid_triangles = f[valid]
            for component in face_components:
                if any(i in non_closed_faces for i in component):
                    continue
                tri = valid_triangles[component]
                local = v[tri]
                # Shift each closed shell to its own origin so distant shells or
                # unused vertices do not cancel out signed volume in float64.
                a, b, c = (local - local[0, 0]).transpose(1, 0, 2)
                component_volume = float(
                    np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6
                )
                component_volumes.append(component_volume)
                inward_components += component_volume < 0
        if (
            boundary == 0
            and non_manifold == 0
            and bad_vertices == 0
            and valid.all()
            and consistent
            and not conflicts
        ):
            volume = float(math.fsum(component_volumes))
        return {
            "num_vertices": len(v),
            "num_faces": len(f),
            "num_components": components,
            "boundary_edges": int(boundary),
            "non_manifold_edges": int(non_manifold),
            "non_manifold_vertices": bad_vertices,
            "degenerate_faces": int((~valid).sum()),
            "duplicate_faces": int(duplicate_faces),
            "duplicate_vertices": int(duplicates),
            "unused_vertices": int(len(v) - len(used)),
            "is_manifold": not non_manifold and not bad_vertices and bool(valid.all()),
            "is_closed": boundary == 0 and bool(valid.all()),
            "is_orientable": None if non_manifold else not conflicts,
            "winding_consistent": bool(consistent and not conflicts),
            "signed_volume": volume,
            "inward_components": int(inward_components),
            "bounds_min": v.min(axis=0).tolist(),
            "bounds_max": v.max(axis=0).tolist(),
            "self_intersection": None,
            "self_intersection_verified": False,
            "self_intersection_check": "unavailable",
            "limitations": [
                "Topology-only pass. Triangle intersections have not been checked."
            ],
        }

    def apply(self, mesh, operation, parameters):
        if operation not in self.supported_actions:
            raise ValueError(f"{operation} requires the native or Blender backend")
        if parameters.get("distance", 0) != 0:
            raise ValueError(
                "NumPy clean only merges exactly coincident vertices; use Blender for a tolerance"
            )
        if operation == "remove_loose_geometry":
            from ..geometry import remove_unused_vertices

            return remove_unused_vertices(mesh)
        result = mesh.copy()
        if operation == "clean":
            stats = self.inspect_topology(mesh)
            if not any(
                stats[key]
                for key in (
                    "duplicate_vertices",
                    "unused_vertices",
                    "degenerate_faces",
                    "duplicate_faces",
                )
            ):
                result.metadata["topology_preserved"] = True
                return result
            vertices, inv = np.unique(mesh.vertices, axis=0, return_inverse=True)
            faces = inv.ravel()[mesh.faces]
            tmp = MeshData(vertices, faces, mesh.metadata)
            faces = faces[_valid_faces(tmp)]
            if not len(faces):
                raise ValueError("cleanup would remove every face")
            _, indices = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
            faces = faces[np.sort(indices)]
            used = np.unique(faces)
            mapping = np.full(len(vertices), -1, dtype=np.int64)
            mapping[used] = np.arange(len(used))
            result = MeshData(vertices[used], mapping[faces], mesh.metadata)
            result.metadata["topology_preserved"] = np.array_equal(
                result.faces, mesh.faces
            ) and len(result.vertices) == len(mesh.vertices)
        else:
            if not _valid_faces(mesh).all():
                raise ValueError("clean degenerate faces before orienting")
            edges, _, flips, components, conflicts = _topology(mesh.faces)
            if conflicts or any(len(x) > 2 for x in edges.values()):
                raise ValueError(
                    "cannot orient non-orientable or edge-non-manifold geometry without changing topology"
                )
            faces = mesh.faces.copy()
            selected = [i for i, flip in flips.items() if flip]
            faces[selected] = faces[selected][:, [0, 2, 1]]
            non_closed_faces = {
                face
                for incident in edges.values()
                if len(incident) != 2
                for face, _ in incident
            }
            from ..orientation import orient_shells

            result.metadata["orientation"] = orient_shells(
                mesh,
                faces,
                components,
                non_closed_faces,
                set(selected),
                parameters.get("shell_mode", "preserve_nested"),
            )
            result.faces = faces
            result.metadata["topology_preserved"] = True
        return result
