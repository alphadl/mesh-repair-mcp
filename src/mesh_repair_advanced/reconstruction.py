"""Preflight a voxel reconstruction before asking the engine to allocate a grid."""

import math

import numpy as np


def validate_voxel_size(vertices: np.ndarray, voxel_size: float) -> None:
    if isinstance(voxel_size, bool) or not isinstance(voxel_size, (float, int)):
        raise ValueError(
            "voxel_size must be an explicit positive finite length in input coordinate units"
        )
    if not math.isfinite(voxel_size) or voxel_size <= 0:
        raise ValueError(
            "voxel_size must be an explicit positive finite length in input coordinate units"
        )
    with np.errstate(over="ignore", invalid="ignore"):
        dimensions = np.ceil(np.ptp(vertices, axis=0) / voxel_size) + 3
        cells = np.prod(dimensions)
    if not np.isfinite(cells) or cells > 100_000_000:
        raise ValueError(
            "voxel_size would exceed the 100 million-cell bounding-grid budget; choose a larger size"
        )
