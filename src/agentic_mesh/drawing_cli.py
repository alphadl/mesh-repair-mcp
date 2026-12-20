"""Shared arguments for planning, verifying and rerunning parametric plate exports."""

from pathlib import Path
import json
import sys


def drawing_options(parser, *, allow_contract=True):
    source = parser.add_mutually_exclusive_group(required=not allow_contract)
    if allow_contract:
        source.add_argument("--contract", type=Path, help="Acceptance criteria JSON")
    source.add_argument("--plan", type=Path, help="Plan written by mesh-repair plan")
    source.add_argument(
        "--requirements", help="Original English or Chinese plate specification in mm"
    )
    parser.add_argument("--expect-plan-id", help="Reject a different plan or request")


def read_drawing(options, read_json):
    values = {"expected_plan_id": options.expect_plan_id}
    if options.plan is not None:
        values["plan"] = read_json(options.plan)
    elif options.requirements is not None:
        values["requirements"] = options.requirements
    elif options.contract is not None:
        values["acceptance"] = read_json(options.contract)
    return values


def add_planning(commands):
    plan = commands.add_parser(
        "plan", help="Prepare a plate drawing before reading any geometry"
    )
    plan.add_argument(
        "requirements", help="English or Chinese plate specification in mm"
    )
    plan.add_argument(
        "--out", type=Path, help="Write a new reusable plan JSON if fully specified"
    )
    loop = commands.add_parser(
        "plate-loop",
        help="Generate a two-bore plate, verify its STL, correct a source parameter and recheck",
    )
    drawing_options(loop, allow_contract=False)
    loop.add_argument(
        "--out",
        type=Path,
        required=True,
        help="New folder for the plan, revisions and reports",
    )
    loop.add_argument(
        "--engine",
        choices=["builtin", "openscad", "build123d", "cadquery"],
        default="builtin",
    )
    loop.add_argument("--lang", choices=["en", "zh"], default="en")
    init = loop.add_mutually_exclusive_group()
    init.add_argument(
        "--right-x",
        type=float,
        help="Try this initial right bore X before checking against the drawing",
    )
    init.add_argument(
        "--initial",
        type=Path,
        help="Initial source parameters JSON with centers and diameters",
    )


def run_planning(options, read_json):
    from mesh_repair_advanced.plans import make_plan, validate_plan

    if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if options.command == "plan":
            reply = make_plan(options.requirements)
            if reply["plan"] and options.out is not None:
                with options.out.expanduser().open("x", encoding="utf-8") as stream:
                    json.dump(
                        reply["plan"],
                        stream,
                        indent=2,
                        ensure_ascii=False,
                        allow_nan=False,
                    )
                    stream.write("\n")
        else:
            from .plate_loop import run_plate_loop

            if options.plan is None:
                reply = make_plan(options.requirements)
            else:
                reply = {"plan": read_json(options.plan)}
            if reply.get("status") != "needs_review":
                plan = validate_plan(reply["plan"], options.expect_plan_id)
                reply = run_plate_loop(
                    plan,
                    options.out,
                    engine=options.engine,
                    language=options.lang,
                    right_x=options.right_x,
                    initial=read_json(options.initial)
                    if options.initial is not None
                    else None,
                )
        print(json.dumps(reply, ensure_ascii=False, allow_nan=False, indent=2))
        return {"ready": 0, "planned": 0, "failed": 1, "needs_review": 3}[
            reply["status"]
        ]
    except (
        ValueError,
        TypeError,
        OSError,
        RuntimeError,
        OverflowError,
        ImportError,
    ) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 2
