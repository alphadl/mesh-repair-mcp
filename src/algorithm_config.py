"""Resource and quality limits used by the mesh-repair algorithms."""

# Keep only the largest components after filtering small, unhealthy components.  This
# also places a hard bound on pairwise component-intersection tests.
MAX_COMPONENT_NUM = 200

# Approximate upper bound passed to MeshLib when selecting the voxel size for
# robust offset repair of the retained component with the longest AABB diagonal.
MAX_VOXEL_NUM = 100_000_000

# Other components scale the voxel budget by their relative AABB diagonal.
# Keep this floor positive and no greater than MAX_VOXEL_NUM.
MIN_VOXEL_NUM = 125_000

# Offset reconstruction can create an unnecessarily dense surface.  Preserve
# at least this many faces (or the original face count, whichever is larger)
# when decimating its result.
ROBUST_REPAIR_MIN_FACE_NUM = 10_000

# Collapse edges below this length after boolean unions, in input mesh units.
SHORT_EDGE_THRESHOLD = 1e-6
