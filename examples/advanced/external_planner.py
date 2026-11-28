"""A tiny executable planner protocol example, NOT an LLM.

Configure ExternalCommandPlanner([sys.executable, 'examples/advanced/external_planner.py']).
Replace the decision below with any model/agent integration; keep stdout one JSON.
"""

import json
import sys

observation = json.loads(sys.stdin.readline())
# This example deliberately defers to review instead of inventing repair success.
print(
    json.dumps(
        {
            "action": "request_review",
            "reason": "Example planner received an observation; connect a model to choose an allowed repair action.",
        }
    )
)
