"""Read one observation from stdin and return a review request on stdout.

Pass [sys.executable, "examples/advanced/external_planner.py"] to
ExternalCommandPlanner. Replace the fixed decision below with your planner.
"""

import json
import sys

json.loads(sys.stdin.readline())
print(
    json.dumps(
        {
            "action": "request_review",
            "reason": "This example delegates the repair decision to the reviewer.",
        }
    )
)
