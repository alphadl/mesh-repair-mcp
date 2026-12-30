"""Independent link walks and evidence checks for the pinned GLB study."""

from collections import defaultdict
import json
from pathlib import Path
import unittest

import numpy as np

from benchmarks.generated.recount import vertex_summary
from mesh_repair_advanced.glb_audit import _metrics, vertex_changes


def walk_links(faces):
    links = defaultdict(lambda: defaultdict(list))
    for a, b, c in faces:
        for v, x, y in ((a, b, c), (b, c, a), (c, a, b)):
            links[v][x].append(y)
            links[v][y].append(x)
    bad = []
    for vertex, graph in links.items():
        pending = [next(iter(graph))]
        seen = set()
        while pending:
            node = pending.pop()
            if node not in seen:
                seen.add(node)
                pending.extend(graph[node])
        if len(seen) != len(graph) or any(
            len(neighbors) > 2 for neighbors in graph.values()
        ):
            bad.append(vertex)
    return sorted(bad)


class VertexStudy(unittest.TestCase):
    def test_location_comparison_uses_full_ids_before_sampling(self):
        original = np.arange(1000)
        after = original.copy()
        after[500] = 2000
        delta, _ = vertex_changes(original, after)
        self.assertEqual(999, delta["persistent_defects"])
        self.assertEqual([500], delta["examples"]["resolved"])
        self.assertEqual([2000], delta["examples"]["introduced"])
        self.assertEqual(24, len(delta["examples"]["persistent"]))

    def test_permuted_random_links_against_explicit_walk(self):
        rng = np.random.default_rng(20)
        for _ in range(100):
            v = rng.normal(size=(25, 3))
            f = rng.integers(0, len(v), size=(rng.integers(1, 60), 3), dtype=np.int32)
            # Random continuous points have no collinear triples here.
            kept = [face for face in f if len(set(face)) == 3]
            _, _, _, ids = _metrics(v, f, links=True)
            self.assertEqual(walk_links(kept), ids.tolist())

    def test_pinned_measurements_and_provenance(self):
        root = Path(__file__).resolve().parents[1] / "benchmarks" / "generated"
        original = json.loads((root / "results.json").read_text(encoding="utf-8"))
        evidence = json.loads((root / "vertex-links.json").read_text(encoding="utf-8"))
        counts = vertex_summary(original, evidence)
        self.assertEqual(
            counts["all_files"],
            dict(
                files=100,
                indexed=65,
                positions=29,
                first=0,
                increase=19,
                introduced=28,
                new_disconnected=24,
                fewer_with_new=9,
            ),
        )
        self.assertEqual(
            counts["boundaries_disappeared"],
            dict(
                files=52,
                indexed=50,
                positions=14,
                first=0,
                increase=6,
                introduced=13,
                new_disconnected=9,
                fewer_with_new=7,
            ),
        )
        self.assertEqual(counts["disappeared_without_overfull_edges"]["positions"], 0)
        for key, value in (
            ("sha256", "0" * 64),
            ("indexed", None),
            ("positions", -1),
            ("introduced", 2),
            ("resolved", None),
            ("persistent", 1),
            ("unchanged", False),
        ):
            rows = evidence["rows"].copy()
            rows[61] = dict(rows[61], **{key: value})
            with self.assertRaises(ValueError):
                vertex_summary(original, dict(evidence, rows=rows))
