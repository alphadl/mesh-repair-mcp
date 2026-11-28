"""Execute explicitly inside Blender's Text Editor to enable fixed-command tools.

Does not change Blender preferences or install a system addon. Set the optional
MESH_REPAIR_LIVE_DIRECTORY env var before execution to choose a private directory.
"""

import os
from pathlib import Path
import sys

REPOSITORY = Path(__file__).resolve().parents[2]
if str(REPOSITORY / "src") not in sys.path:
    sys.path.insert(0, str(REPOSITORY / "src"))
from mesh_repair_advanced.runtime import install_live_bridge

DIRECTORY = os.getenv(
    "MESH_REPAIR_LIVE_DIRECTORY", str(REPOSITORY / "outputs" / "live_bridge")
)
print(install_live_bridge(DIRECTORY))
