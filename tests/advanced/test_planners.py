from __future__ import annotations
import base64
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
from mesh_repair_advanced.planners import (
    PlannerError,
    CallablePlanner,
    ScriptedPlanner,
    ExternalCommandPlanner,
    HTTPChatPlanner,
    parse_plan,
    validate_plan,
    plan_schema,
)


class PlannerTests(unittest.TestCase):
    def test_action_validation_and_schema(self):
        self.assertEqual(
            validate_plan({"action": "apply", "operation": "orient"})["parameters"], {}
        )
        self.assertEqual(validate_plan({"action": "finish"})["action"], "finish")
        self.assertEqual(plan_schema()["properties"]["action"]["type"], "string")
        for value in (
            {"action": "exec", "code": "print(1)"},
            {"action": "apply", "operation": "exec"},
            {"action": "apply", "operation": "orient", "parameters": {"oops": 1}},
            {"action": "finish", "operation": "clean"},
            {
                "action": "apply",
                "operation": "clean",
                "parameters": {"distance": float("nan")},
            },
            {"action": "apply", "operation": "orient", "region": []},
        ):
            with self.subTest(value=str(value)), self.assertRaises(PlannerError):
                validate_plan(value)

    def test_json_fences_accepted_but_prose_and_code_not_executed(self):
        self.assertEqual(
            parse_plan('```json\n{"action":"finish"}\n```')["action"], "finish"
        )
        for value in (
            'hello {"action":"finish"}',
            "import os",
            '{"action":"apply","operation":"clean","parameters":{"distance":NaN}}',
        ):
            with self.assertRaises(PlannerError):
                parse_plan(value)

    def test_callable_protects_observation_and_validates(self):
        observation = {"values": [1]}

        def callback(value):
            value["values"].append(2)
            return {"action": "request_review", "reason": "No changes"}

        self.assertEqual(
            CallablePlanner(callback).propose(observation)["action"], "request_review"
        )
        self.assertEqual(observation, {"values": [1]})

    def test_scripted_planner_is_explicit_baseline(self):
        planner = ScriptedPlanner([{"action": "apply", "operation": "orient"}])
        self.assertEqual(planner.propose({})["operation"], "orient")
        self.assertEqual(planner.propose({})["action"], "request_review")

    def test_external_command_roundtrip_no_shell(self):
        code = 'import json,sys; obs=json.load(sys.stdin); print(json.dumps({"action":"finish","reason":obs["label"]}))'
        planner = ExternalCommandPlanner([sys.executable, "-c", code])
        self.assertEqual(planner.propose({"label": "seen"})["reason"], "seen")
        with self.assertRaises(PlannerError):
            ExternalCommandPlanner("echo shell")

    def test_external_command_timeout_and_bad_response(self):
        with self.assertRaisesRegex(PlannerError, "timed out"):
            ExternalCommandPlanner(
                [sys.executable, "-c", "import time;time.sleep(5)"], timeout=0.03
            ).propose({})
        with self.assertRaises(PlannerError):
            ExternalCommandPlanner([sys.executable, "-c", 'print("bad")']).propose({})

    def test_external_errors_do_not_expose_stderr_secrets(self):
        planner = ExternalCommandPlanner(
            [
                sys.executable,
                "-c",
                'import sys; print("SECRET_TOKEN",file=sys.stderr);sys.exit(1)',
            ]
        )
        with self.assertRaises(PlannerError) as cm:
            planner.propose({})
        self.assertNotIn("SECRET_TOKEN", str(cm.exception))

    def test_http_model_and_url_are_explicit(self):
        for kwargs in (
            {"endpoint": "https://example.org/api", "model": ""},
            {"endpoint": "http://public.example.org/api", "model": "model"},
            {"endpoint": "https://key@example.org/api", "model": "model"},
        ):
            with self.assertRaises(PlannerError):
                HTTPChatPlanner(**kwargs)
        planner = HTTPChatPlanner(
            endpoint="http://localhost:8000/v1/chat/completions",
            model="local-model",
            token="test-secret",
        )
        self.assertNotIn("test-secret", repr(planner))

    def test_http_payload_is_provider_neutral_and_parsed(self):
        planner = HTTPChatPlanner(
            endpoint="https://example.org/chat",
            model="chosen-model",
            token="test-secret",
        )

        class Reply(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        observed = {}

        class Opener:
            def open(self, request, timeout):
                observed["body"] = json.loads(request.data)
                observed["headers"] = dict(request.header_items())
                return Reply(
                    json.dumps(
                        {
                            "choices": [
                                {
                                    "message": {
                                        "content": '{"action":"request_review","reason":"insufficient evidence"}'
                                    }
                                }
                            ]
                        }
                    ).encode()
                )

        with patch("urllib.request.build_opener", return_value=Opener()):
            answer = planner.propose({"diagnostics": {}})
        self.assertEqual(answer["action"], "request_review")
        self.assertEqual(observed["body"]["model"], "chosen-model")
        self.assertNotIn("response_format", observed["body"])
        self.assertEqual(observed["headers"]["Authorization"], "Bearer test-secret")

    def test_http_error_does_not_expose_body_or_token(self):
        planner = HTTPChatPlanner(
            endpoint="https://example.org/chat", model="x", token="secret"
        )

        class Opener:
            def open(self, *args, **kwargs):
                raise urllib.error.HTTPError(
                    "https://example.org/?secret", 401, "SECRET", {}, None
                )

        with (
            patch("urllib.request.build_opener", return_value=Opener()),
            self.assertRaises(PlannerError) as cm,
        ):
            planner.propose({})
        self.assertEqual(str(cm.exception), "Planner endpoint returned HTTP 401")

    def test_image_transmission_is_opt_in_and_confined(self):
        with tempfile.TemporaryDirectory() as root:
            image = Path(root) / "image.png"
            image.write_bytes(b"\x89PNG\r\n\x1a\nTEST")
            planner = HTTPChatPlanner(
                endpoint="http://localhost:8000/chat",
                model="vision",
                include_images=True,
                image_root=root,
            )
            self.assertEqual(
                len(planner._images({"images": [{"path": str(image)}]})), 1
            )
            self.assertEqual(planner._images({"images": [{"path": "/etc/passwd"}]}), [])
        with self.assertRaises(PlannerError):
            HTTPChatPlanner(
                endpoint="https://example.org/chat", model="x", include_images=True
            )


if __name__ == "__main__":
    unittest.main()
