"""Controlled tests on real local surfaces. No texture or full-asset repair claims."""
import argparse
import json
import time
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from adapters import repair
from collect import metrics


def patch(v, f, size=256):
    """Grow an unchanged, coherent, edge-connected patch near a broad triangle."""
    xyz = v[f]
    a, b, c = xyz.transpose(1, 0, 2)
    area = np.linalg.norm(np.cross(b-a, c-a), axis=1)
    centers = xyz.mean(axis=1)
    ordered = np.argsort(-area, kind="stable")
    # Prefer a broad patch, then try alternate scales for disconnected parts.
    seeds = np.r_[ordered[:12], ordered[np.linspace(12, len(f)-1, 48, dtype=int)]]
    for attempt, seed in enumerate(seeds):
        distances = np.sum((centers - centers[seed])**2, axis=1)
        order = np.argsort(distances, kind="stable")[:size*(16 if attempt < 12 else 64)]
        edges = defaultdict(list)
        for index in order:
            x, y, z = map(int, f[index])
            if area[index] > 0:
                for edge in ((x,y), (y,z), (z,x)):
                    edges[edge].append(index)
        queued = deque([seed])
        seen, used, ids = set(), set(), []
        while queued and len(ids) < size:
            i = queued.popleft()
            if i in seen:
                continue
            seen.add(i)
            x, y, z = map(int, f[i])
            loop = [(x,y), (y,z), (z,x)]
            key = tuple(sorted((x,y,z)))
            if area[i] == 0 or key in used or any(e in used for e in loop):
                continue
            used.add(key)
            used.update(loop)
            ids.append(int(i))
            for a0, b0 in loop:
                queued.extend(edges[(b0, a0)])
        if len(ids) == size:
            idx, inverse = np.unique(f[ids], return_inverse=True)
            v0, f0 = v[idx], inverse.reshape(-1, 3)
            m = metrics(v0, f0)
            if m["boundary"] and not any(m[k] for k in ("nonmanifold", "winding", "duplicates", "degenerate")):
                return v0, f0, ids
    raise ValueError("No eligible surface patch")


def challenge(v, f):
    altered = f.copy()
    i = len(f)//2
    altered[i] = altered[i, ::-1]
    return np.vstack((v, v.mean(axis=0))), np.vstack((altered, f[2], [0,0,1]))


def evaluate(v, f, u, g):
    """Exact connectivity and cyclic winding after a bounded one-to-one vertex match."""
    def canon(t):
        return sorted(tuple(np.roll(row, -int(np.argmin(row)))) for row in t)
    scale = np.linalg.norm(np.ptp(v, axis=0))
    du, ix = cKDTree(v).query(u)
    dv, _ = cKDTree(u).query(v)
    distance = float(max(du.max(), dv.max()) / scale)
    valid = len(v) == len(u) == len(set(ix)) and distance <= 1e-6
    same = bool(valid and sorted(map(tuple, np.sort(ix[g], 1))) == sorted(map(tuple, np.sort(f, 1))))
    winding = bool(same and canon(ix[g]) == canon(f))
    m = metrics(u, g)
    return {"same": same, "oriented": winding, "drift": round(distance, 10),
            "edges": m["boundary"], "bad": sum(m[k] for k in ("degenerate","duplicates","nonmanifold","winding"))}


def run(v, f, method, damaged):
    x, y = challenge(v, f) if damaged else (v.copy(), f.copy())
    t = time.perf_counter()
    u, g = repair(method, x, y)
    ms = (time.perf_counter() - t) * 1000
    return dict(ms=round(ms, 3), **evaluate(v, f, u, g))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("method")
    a = p.parse_args()
    if a.method == "prepare":
        for source in sorted(a.directory.glob("[0-9][0-9][0-9].npz")):
            with np.load(source, allow_pickle=False) as npz:
                v, f, ids = patch(npz["v"], npz["f"])
            np.savez(a.directory / ("patch-" + source.name), v=v, f=f, ids=ids)
            print("PATCH", source.stem, "faces", len(f), "seed", ids[0], flush=True)
        return
    for path in sorted(a.directory.glob("patch-*.npz")):
        with np.load(path, allow_pickle=False) as npz:
            v, f = npz["v"], npz["f"]
        record = {"method": a.method, "id": int(path.stem.split("-")[1])}
        for key in ("clean", "damaged"):
            try:
                record[key] = run(v, f, a.method, key == "damaged")
            except Exception as exc:
                record[key] = {"error": type(exc).__name__, "reason": str(exc)[:110]}
        print("\nTEST_ROW", json.dumps(record, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
