"""Run the installed CAD example from a checkout.

python examples/cad_plate.py --out plate-demo
"""

from agentic_mesh.plate_demo import CASES, CONTRACT, main, plate, run, score, write_stl

__all__ = ["CASES", "CONTRACT", "main", "plate", "run", "score", "write_stl"]


if __name__ == "__main__":
    raise SystemExit(main())
